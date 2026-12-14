from agent.BaseAgent import BaseAgent
from agent.risk.RiskControlAgent import risk_control_agent
from agent.test.TestAgent import test_agent
from agent.risk.RefreshTokenRiskControlAgent import refresh_token_risk_control_agent
from agent.categorie.ParcelItemCheckAgent import parcel_item_check_agent
from agent.carriage.ComputeCarriageAgent import compute_carriage_agent
from agent.transport.OrganTypeAgent import organ_type_agent
from agent.transport.CostFactorAgent import cost_factor_agent
from agent.service_scope import service_scope_agent

# 智能体id 与 对应的智能体实例
AGENTS: dict[int, BaseAgent] = {
    risk_control_agent.id(): risk_control_agent,
    test_agent.id(): test_agent,
    refresh_token_risk_control_agent.id(): refresh_token_risk_control_agent,
    parcel_item_check_agent.id(): parcel_item_check_agent,
    compute_carriage_agent.id(): compute_carriage_agent,
    organ_type_agent.id(): organ_type_agent,  # 1005
    cost_factor_agent.id(): cost_factor_agent,  # 1006
    service_scope_agent.id(): service_scope_agent,  # 1007
}
