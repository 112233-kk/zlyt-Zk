package com.itheima.ms.transport.mq;

import cn.hutool.core.collection.CollUtil;
import cn.hutool.json.JSONUtil;
import com.itheima.chaincloud.api.aigc.AIGCFeign;
import com.itheima.chaincloud.common.constant.Constants;
import com.itheima.chaincloud.common.util.ObjectUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.ms.transport.entity.node.AgencyEntity;
import com.itheima.ms.transport.entity.node.BaseEntity;
import com.itheima.ms.transport.entity.node.OLTEntity;
import com.itheima.ms.transport.entity.node.TLTEntity;
import com.itheima.ms.transport.enums.OrganTypeEnum;
import com.itheima.ms.transport.mq.bean.AuthOrgContent;
import com.itheima.ms.transport.mq.bean.AuthOrgMessage;
import com.itheima.ms.transport.repository.OrganRepository;
import com.itheima.ms.transport.service.IService;
import com.itheima.ms.transport.utils.OrganServiceFactory;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.core.ExchangeTypes;
import org.springframework.amqp.rabbit.annotation.Exchange;
import org.springframework.amqp.rabbit.annotation.Queue;
import org.springframework.amqp.rabbit.annotation.QueueBinding;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;

/**
 * 对于权限管家系统消息的处理
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class AuthMQListener {

    private static final String TYPE_ORG = "ORG";
    private static final String OP_ADD = "ADD";
    private static final String OP_UPDATE = "UPDATE";
    private static final String OP_DEL = "DEL";

    /**
     * AI识别置信度阈值，低于该值认为识别结果不可靠
     */
    private static final double CONFIDENCE_THRESHOLD = 0.8;

    private final AIGCFeign aigcFeign;
    private final OrganRepository organRepository;

    @RabbitListener(bindings = @QueueBinding(
            value = @Queue(name = Constants.MQ.Queues.AUTH_TRANSPORT),
            exchange = @Exchange(name = "${rabbitmq.exchange}", type = ExchangeTypes.TOPIC),
            key = "#"
    ))
    public void listenAgencyMsg(String msg) {
        log.info("接收到消息 -> {}", msg);

        if (StrUtil.isBlank(msg)) {
            log.warn("权限系统消息为空，忽略处理");
            return;
        }

        AuthOrgMessage authOrgMessage;
        try {
            authOrgMessage = JSONUtil.toBean(msg, AuthOrgMessage.class);
        } catch (Exception e) {
            log.error("权限系统消息反序列化失败，msg={}", msg, e);
            return;
        }

        if (StrUtil.notEquals(authOrgMessage.getType(), TYPE_ORG)) {
            log.debug("非机构消息，type={}", authOrgMessage.getType());
            return;
        }

        if (CollUtil.isEmpty(authOrgMessage.getContent())) {
            log.warn("机构消息content为空，msg={}", msg);
            return;
        }

        var operation = authOrgMessage.getOperation();
        for (var content : authOrgMessage.getContent()) {
            //不捕获异常，处理失败时向上抛出，由MQ的重试机制和失败持久化机制兜底，避免数据丢失
            this.invoke(content, operation);
        }
    }

    /**
     * 处理单条机构变更消息
     *
     * @param content   机构内容
     * @param operation 操作类型
     */
    private void invoke(AuthOrgContent content, String operation) {
        if (!this.checkContent(content, operation)) {
            return;
        }

        //先按bid查询已有节点，存在时以节点自身的类型为准，避免改名或非规则命名导致误判
        var existingType = this.queryOrganType(content.getId());
        if (existingType == null && StrUtil.equalsIgnoreCase(OP_DEL, operation)) {
            log.warn("删除机构时未找到对应节点，bid={}, name={}", content.getId(), content.getName());
            return;
        }

        var organType = this.resolveOrganType(content, existingType);
        if (organType == null) {
            log.warn("无法识别机构类型，bid={}, name={}", content.getId(), content.getName());
            return;
        }

        var entity = this.buildEntity(content, organType);
        if (entity == null) {
            log.warn("构建机构实体失败，bid={}, name={}, organType={}", content.getId(), content.getName(), organType);
            return;
        }
        var service = OrganServiceFactory.getBean(organType.getCode());

        // 执行操作，节点已存在时新增按更新处理，保证消息重复投递的幂等性
        this.execute(operation, service, entity, existingType != null);
    }

    /**
     * 校验消息内容
     */
    private boolean checkContent(AuthOrgContent content, String operation) {
        if (content == null) {
            log.warn("机构节点内容为空，忽略处理");
            return false;
        }
        if (ObjectUtil.isEmpty(content.getId())) {
            log.warn("机构bid为空，content={}", JSONUtil.toJsonStr(content));
            return false;
        }
        if (!isValidOperation(operation)) {
            log.warn("未知操作类型，operation={}, content={}", operation, JSONUtil.toJsonStr(content));
            return false;
        }
        //新增、更新需要有机构名称；删除只依赖bid，不强制名称
        if (!StrUtil.equalsIgnoreCase(OP_DEL, operation) && StrUtil.isBlank(content.getName())) {
            log.warn("机构名称为空，content={}", JSONUtil.toJsonStr(content));
            return false;
        }
        return true;
    }

    private boolean isValidOperation(String operation) {
        return StrUtil.equalsAnyIgnoreCase(operation, OP_ADD, OP_UPDATE, OP_DEL);
    }

    /**
     * 按bid查询已有节点的机构类型，节点不存在时返回null
     */
    private OrganTypeEnum queryOrganType(Long bid) {
        var organDTO = this.organRepository.findByBid(bid);
        if (ObjectUtil.isEmpty(organDTO) || ObjectUtil.isEmpty(organDTO.getType())) {
            return null;
        }
        return OrganTypeEnum.codeOf(organDTO.getType());
    }

    /**
     * 识别机构类型：已有节点优先使用节点自身的类型，否则按名称规则识别，规则匹配不到再走AI兜底
     */
    private OrganTypeEnum resolveOrganType(AuthOrgContent content, OrganTypeEnum existingType) {
        if (existingType != null) {
            return existingType;
        }
        var name = content.getName();
        if (StrUtil.endWith(name, "转运中心")) {
            return OrganTypeEnum.OLT;
        }
        if (StrUtil.endWith(name, "分拣中心")) {
            return OrganTypeEnum.TLT;
        }
        if (StrUtil.endWith(name, "营业部")) {
            return OrganTypeEnum.AGENCY;
        }

        // AI兜底识别
        return this.resolveOrganTypeByAI(content);
    }

    /**
     * 通过AI识别机构类型
     */
    private OrganTypeEnum resolveOrganTypeByAI(AuthOrgContent content) {
        try {
            var organTypeResponse = aigcFeign.identifyOrganType(content.getName());
            if (organTypeResponse == null) {
                log.warn("AI服务返回空结果，bid={}, name={}", content.getId(), content.getName());
                return null;
            }
            if (organTypeResponse.getConfidence() < CONFIDENCE_THRESHOLD) {
                log.warn("AI识别置信度低于阈值，置信度：{}，bid={}, name={}, organTypeResponse={}",
                        organTypeResponse.getConfidence(), content.getId(), content.getName(), organTypeResponse);
                return null;
            }
            var organType = organTypeResponse.getOrganType();
            if (StrUtil.equalsIgnoreCase("UNKNOWN", organType)) {
                log.warn("AI返回未知机构类型：{}", organTypeResponse);
                return null;
            }
            return OrganTypeEnum.valueOf(organType);
        } catch (Exception e) {
            //AI服务异常不影响主流程
            log.error("调用AI机构类型识别服务失败，bid={}, name={}", content.getId(), content.getName(), e);
        }
        return null;
    }

    /**
     * 构建机构节点实体
     */
    private BaseEntity buildEntity(AuthOrgContent content, OrganTypeEnum organType) {
        BaseEntity entity;
        switch (organType) {
            case OLT:
                entity = new OLTEntity();
                //一级转运中心是根节点，parentId固定为0
                entity.setParentId(0L);
                break;
            case TLT:
                entity = new TLTEntity();
                entity.setParentId(content.getParentId());
                break;
            case AGENCY:
                entity = new AgencyEntity();
                entity.setParentId(content.getParentId());
                break;
            default:
                return null;
        }
        entity.setBid(content.getId());
        entity.setName(content.getName());
        entity.setStatus(content.getStatus());
        return entity;
    }

    /**
     * 执行具体的增删改操作
     *
     * @param exists 节点是否已存在，新增时用于保证消息重复投递的幂等性
     */
    private void execute(String operation, IService service, BaseEntity entity, boolean exists) {
        switch (operation.toUpperCase()) {
            case OP_ADD:
                if (exists) {
                    log.warn("机构已存在，按更新处理，bid={}", entity.getBid());
                    this.doUpdate(service, entity);
                } else {
                    service.create(entity);
                }
                break;
            case OP_UPDATE:
                this.doUpdate(service, entity);
                break;
            case OP_DEL:
                service.deleteByBid(entity.getBid());
                break;
            default:
                log.warn("未支持的操作类型，operation={}, bid={}", operation, entity.getBid());
        }
    }

    /**
     * 更新节点，未找到对应节点时记录日志，便于排查类型不一致的问题
     */
    private void doUpdate(IService service, BaseEntity entity) {
        var result = service.update(entity);
        if (ObjectUtil.isEmpty(result)) {
            log.warn("更新机构失败，未找到对应类型的节点，bid={}, name={}", entity.getBid(), entity.getName());
        }
    }

}
