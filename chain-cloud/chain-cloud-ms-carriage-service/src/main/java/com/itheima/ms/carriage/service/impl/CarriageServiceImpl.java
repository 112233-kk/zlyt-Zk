package com.itheima.ms.carriage.service.impl;

import cn.hutool.core.collection.CollStreamUtil;
import cn.hutool.core.collection.CollUtil;
import cn.hutool.core.stream.StreamUtil;
import cn.hutool.core.util.ArrayUtil;
import cn.hutool.core.util.NumberUtil;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.itheima.chaincloud.api.base.common.AreaFeign;
import com.itheima.chaincloud.common.exception.CCException;
import com.itheima.chaincloud.common.util.ObjectUtil;
import com.itheima.chaincloud.common.util.StrUtil;
import com.itheima.chaincloud.domain.base.basic.AreaDTO;
import com.itheima.chaincloud.domain.carriage.constant.CarriageConstant;
import com.itheima.chaincloud.domain.carriage.domain.CarriageDTO;
import com.itheima.chaincloud.domain.carriage.domain.WaybillDTO;
import com.itheima.chaincloud.domain.carriage.enums.EconomicRegionEnum;
import com.itheima.ms.carriage.entity.CarriageEntity;
import com.itheima.ms.carriage.enums.CarriageExceptionEnum;
import com.itheima.ms.carriage.mapper.CarriageMapper;
import com.itheima.ms.carriage.service.CarriageService;
import com.itheima.ms.carriage.utils.CarriageUtils;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.math.RoundingMode;
import java.util.Collection;
import java.util.List;
import java.util.stream.Collectors;

@Slf4j
@Service
public class CarriageServiceImpl extends ServiceImpl<CarriageMapper, CarriageEntity> implements CarriageService {

    /**
     * 区域服务，用于根据市级id查询所属省份
     */
    @Resource
    private AreaFeign areaFeign;

    @Override
    public List<CarriageDTO> findAll() {
        // 构造查询条件
        LambdaQueryWrapper<CarriageEntity> queryWrapper = Wrappers.<CarriageEntity>lambdaQuery()
                //按创建时间倒序
                .orderByDesc(CarriageEntity::getCreated);
        // 查询数据库
        List<CarriageEntity> list = super.list(queryWrapper);

        //转化对象，返回集合数据
        return CollStreamUtil.toList(list, CarriageUtils::toDTO);
    }

    @Override
    public CarriageDTO saveOrUpdate(CarriageDTO carriageDto) {
        //1. 设置查询条件，查询运费模板列表
        LambdaQueryWrapper<CarriageEntity> queryWrapper = Wrappers.<CarriageEntity>lambdaQuery()
                .eq(CarriageEntity::getTemplateType, carriageDto.getTemplateType())
                .eq(CarriageEntity::getTransportType, CarriageConstant.REGULAR_FAST);
        List<CarriageEntity> list = super.list(queryWrapper);

        //2. 判断是否为经济区互寄，如果不是，需要进一步的判断是否重复，如果是，需要判断关联城市是否重复
        if (ObjectUtil.notEqual(carriageDto.getTemplateType(), CarriageConstant.ECONOMIC_ZONE)) {
            if (CollUtil.isNotEmpty(list) && ObjectUtil.isEmpty(carriageDto.getId())) {
                //模板已经存在，数据重复
                throw new CCException(CarriageExceptionEnum.NOT_ECONOMIC_ZONE_REPEAT);
            }
            //更新时判断是否已经存在该类型的模板
            long count = StreamUtil.of(list)
                    .filter(carriageEntity -> ObjectUtil.notEqual(carriageEntity.getId(), carriageDto.getId()))
                    .count();
            if (count > 0) {
                throw new CCException(CarriageExceptionEnum.NOT_ECONOMIC_ZONE_REPEAT);
            }
            //新增或更新
            return this.saveOrUpdateCarriage(carriageDto);
        }

        //3. 经济区互寄，校验关联城市是否有重复
        if (CollUtil.isEmpty(list)) {
            //直接新增或更新
            return this.saveOrUpdateCarriage(carriageDto);
        }

        //判断重复的思路：先将查询出的运费模板中的关联城市收集起来，传入的关联城市是否在此集合中
        //查询其他模板中所有的经济区列表
        List<String> associatedCityList = StreamUtil.of(list)
                //排除掉自己，检查与其他模板是否存在冲突
                .filter(carriageEntity -> ObjectUtil.notEqual(carriageEntity.getId(), carriageDto.getId()))
                //获取关联城市
                .map(CarriageEntity::getAssociatedCity)
                //将关联城市按照逗号分割
                .map(associatedCity -> StrUtil.split(associatedCity, ','))
                //将上面得到的集合展开，得到字符串
                .flatMap(StreamUtil::of)
                //收集到集合中
                .collect(Collectors.toList());

        //取交集，如果存在交集说明重复
        Collection<String> intersection = CollUtil.intersection(associatedCityList, carriageDto.getAssociatedCityList());
        if (CollUtil.isNotEmpty(intersection)) {
            throw new CCException(CarriageExceptionEnum.ECONOMIC_ZONE_CITY_REPEAT);
        }
        //不重复
        return this.saveOrUpdateCarriage(carriageDto);
    }

    private CarriageDTO saveOrUpdateCarriage(CarriageDTO carriageDto) {
        CarriageEntity carriageEntity = CarriageUtils.toEntity(carriageDto);
        boolean result = super.saveOrUpdate(carriageEntity);
        if (result) {
            return CarriageUtils.toDTO(carriageEntity);
        }
        throw new CCException(CarriageExceptionEnum.SAVE_OR_UPDATE_ERROR);
    }

    @Override
    public CarriageDTO compute(WaybillDTO waybillDTO) {
        // 第一步：查找运费模板（同城 -> 省内 -> 经济区互寄 -> 跨省，优先级递减）
        // 模板决定了使用哪套价格规则：首重价格、续重价格、轻抛系数
        CarriageEntity carriageEntity = this.findTemplate(waybillDTO);

        // 第二步：计算计费重量（体积重量和实际重量取大者，再按计费规则取整）
        double computeWeight = this.computeWeight(carriageEntity, waybillDTO);

        // 第三步：计算运费
        double expense = this.computeExpense(carriageEntity, computeWeight);

        // 组装返回结果：既有模板信息，也有本次计算出的计费重量和运费
        CarriageDTO carriageDTO = CarriageUtils.toDTO(carriageEntity);
        carriageDTO.setComputeWeight(computeWeight);
        carriageDTO.setExpense(expense);
        return carriageDTO;
    }

    /**
     * 查找运费模板
     * <p>
     * 按“同城 -> 省内 -> 经济区互寄 -> 跨省”的优先级逐级判断，
     * 越靠前说明寄收距离越近，运费规则也越具体。
     *
     * @param waybillDTO 运费计算参数
     * @return 命中的运费模板
     */
    private CarriageEntity findTemplate(WaybillDTO waybillDTO) {
        // WaybillDTO 中传的是市级id，先查出区域信息，才能拿到所属省份
        AreaDTO senderArea = this.areaFeign.get(waybillDTO.getSenderCityId());
        AreaDTO receiverArea = this.areaFeign.get(waybillDTO.getReceiverCityId());
        if (ObjectUtil.isEmpty(senderArea) || ObjectUtil.isEmpty(receiverArea)) {
            // 区域都查不到，自然也没有计价规则
            throw new CCException(CarriageExceptionEnum.NOT_FOUND);
        }

        // 1. 同城寄：寄件市和收件市是同一个城市
        if (ObjectUtil.equals(senderArea.getId(), receiverArea.getId())) {
            return this.getTemplateOrThrow(CarriageConstant.SAME_CITY);
        }

        // 2. 省内寄：两个市属于同一个省（省的id就是市的 parentId）
        if (ObjectUtil.equals(senderArea.getParentId(), receiverArea.getParentId())) {
            return this.getTemplateOrThrow(CarriageConstant.SAME_PROVINCE);
        }

        // 3. 经济区互寄：两个省属于同一个经济区（如京津冀、江浙沪等）
        EconomicRegionEnum senderRegion = this.getEconomicRegion(senderArea.getParentId());
        EconomicRegionEnum receiverRegion = this.getEconomicRegion(receiverArea.getParentId());
        if (ObjectUtil.isNotEmpty(senderRegion) && ObjectUtil.equals(senderRegion, receiverRegion)) {
            CarriageEntity entity = this.findEconomicZoneTemplate(senderRegion.getCode());
            if (ObjectUtil.isNotEmpty(entity)) {
                return entity;
            }
        }

        // 4. 跨省：以上都不满足，使用跨省模板兜底
        return this.getTemplateOrThrow(CarriageConstant.TRANS_PROVINCE);
    }

    /**
     * 按模板类型查询模板，查不到则抛出“暂无计价规则”异常
     *
     * @param templateType 模板类型：1-同城寄，2-省内寄，4-跨省
     * @return 运费模板
     */
    private CarriageEntity getTemplateOrThrow(Integer templateType) {
        CarriageEntity entity = this.findByTemplateType(templateType);
        if (ObjectUtil.isEmpty(entity)) {
            throw new CCException(CarriageExceptionEnum.NOT_FOUND);
        }
        return entity;
    }

    /**
     * 根据省份id查找所属的经济区
     *
     * @param provinceId 省份id
     * @return 经济区枚举，不属于任何经济区时返回 null
     */
    private EconomicRegionEnum getEconomicRegion(Long provinceId) {
        if (ObjectUtil.isEmpty(provinceId)) {
            return null;
        }
        // 遍历四个经济区，只要省份id在某个经济区的省份数组中，就属于该经济区
        for (EconomicRegionEnum region : EconomicRegionEnum.values()) {
            if (ArrayUtil.contains(region.getValue(), provinceId)) {
                return region;
            }
        }
        return null;
    }

    /**
     * 查询经济区互寄模板
     * <p>
     * 经济区互寄允许存在多个模板，每个模板用 associatedCity 记录它覆盖的经济区编码（逗号分隔，如 "2,3"），
     * 因此需要先查出所有经济区模板，再挑出包含指定经济区编码的那一条。
     *
     * @param regionCode 经济区编码：2-京津冀，3-江浙沪，4-川渝，5-黑吉辽
     * @return 运费模板，没有匹配的模板时返回 null
     */
    private CarriageEntity findEconomicZoneTemplate(String regionCode) {
        LambdaQueryWrapper<CarriageEntity> queryWrapper = Wrappers.<CarriageEntity>lambdaQuery()
                .eq(CarriageEntity::getTemplateType, CarriageConstant.ECONOMIC_ZONE)
                .eq(CarriageEntity::getTransportType, CarriageConstant.REGULAR_FAST)
                .orderByDesc(CarriageEntity::getCreated);
        List<CarriageEntity> list = super.list(queryWrapper);
        if (CollUtil.isEmpty(list)) {
            return null;
        }
        // 逐个模板比对，关联城市中包含当前经济区编码即为命中
        for (CarriageEntity entity : list) {
            List<String> associatedCityList = StrUtil.split(entity.getAssociatedCity(), ',');
            if (CollUtil.contains(associatedCityList, regionCode)) {
                return entity;
            }
        }
        return null;
    }

    /**
     * 计算计费重量
     * <p>
     * ① 体积 ÷ 轻抛系数 = 体积重量（体积取“传入体积”和“长×宽×高”中的较大值，两者都为空按0处理）
     * ② 取 max(实际重量, 体积重量)
     * ③ 按计费规则处理小数位：
     * 不满1kg按1kg；10kg以下保留1位小数；10~100kg以0.5kg为单位进位；100kg以上四舍五入取整
     *
     * @param carriageEntity 运费模板（提供轻抛系数）
     * @param waybillDTO     运费计算参数（提供重量、体积、长宽高）
     * @return 计费重量
     */
    private double computeWeight(CarriageEntity carriageEntity, WaybillDTO waybillDTO) {
        // ① 计算体积：传入体积 和 长×宽×高 取最大值，两者都为空时体积按0处理
        Integer volume = 0;
        if (ObjectUtil.isNotEmpty(waybillDTO.getVolume())) {
            volume = waybillDTO.getVolume();
        }
        if (ObjectUtil.isNotEmpty(waybillDTO.getMeasureLong())
                && ObjectUtil.isNotEmpty(waybillDTO.getMeasureWidth())
                && ObjectUtil.isNotEmpty(waybillDTO.getMeasureHigh())) {
            // 长宽高都有值时，算出体积后和传入的体积比较，取较大的那个
            volume = Math.max(volume,
                    waybillDTO.getMeasureLong() * waybillDTO.getMeasureWidth() * waybillDTO.getMeasureHigh());
        }
        // ① 体积重量 = 体积 ÷ 轻抛系数，保留1位小数
        double volumeWeight = NumberUtil.div(volume, carriageEntity.getLightThrowingCoefficient(), 1).doubleValue();
        // ② 计费重量取实际重量和体积重量中较大的那个，避免“轻抛货”按实际重量少收费
        double computeWeight = NumberUtil.max(volumeWeight, NumberUtil.round(waybillDTO.getWeight(), 1).doubleValue());

        // ③ 按计费规则处理小数位
        // 不满1kg，按1kg计费
        if (computeWeight <= 1) {
            return 1;
        }
        // 10kg以下，保留1位小数，不做进位
        if (computeWeight <= 10) {
            return computeWeight;
        }
        // 100kg以上，四舍五入取整：108.4kg按108kg收费，108.5kg按109kg收费
        if (computeWeight >= 100) {
            return NumberUtil.round(computeWeight, 0).doubleValue();
        }
        // 10~100kg，以0.5kg为一个计量单位进位：
        // 18.1kg、18.4kg按18.5kg收费，18.6kg按19kg收费
        int integer = NumberUtil.round(computeWeight, 0, RoundingMode.DOWN).intValue();
        double decimalPart = NumberUtil.sub(computeWeight, integer);
        if (decimalPart == 0) {
            return integer;
        }
        if (decimalPart <= 0.5) {
            return NumberUtil.add(integer, 0.5);
        }
        return NumberUtil.add(integer, 1);
    }

    /**
     * 计算运费
     * <p>
     * 运费 = 首重价格 + (计费重量 - 1) × 续重价格，首重按1kg计算。
     *
     * @param carriageEntity 运费模板（提供首重价格、续重价格）
     * @param computeWeight  计费重量
     * @return 运费，保留一位小数
     */
    private double computeExpense(CarriageEntity carriageEntity, double computeWeight) {
        double expense = carriageEntity.getFirstWeight()
                + (computeWeight - 1) * carriageEntity.getContinuousWeight();
        // 结果保留一位小数，避免出现 20.000000001 这类浮点误差
        return NumberUtil.round(expense, 1).doubleValue();
    }


    @Override
    public CarriageEntity findByTemplateType(Integer templateType) {
        if (ObjectUtil.equals(templateType, CarriageConstant.ECONOMIC_ZONE)) {
            throw new CCException(CarriageExceptionEnum.METHOD_CALL_ERROR);
        }
        LambdaQueryWrapper<CarriageEntity> queryWrapper = Wrappers.lambdaQuery(CarriageEntity.class).eq(CarriageEntity::getTemplateType, templateType).eq(CarriageEntity::getTransportType, CarriageConstant.REGULAR_FAST);
        return super.getOne(queryWrapper);
    }
}
