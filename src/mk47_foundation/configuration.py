from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from .canonical import sha256_hex

CONFIGURATION_SCHEMA_VERSION = "1.0.0"
HASH_INCLUDED_FIELDS = ("algorithmVersion", "strategyVersion", "dataPolicyVersion", "timeframeConfiguration", "indicatorConfiguration", "riskConfiguration", "executionPolicyVersion")
HASH_EXCLUDED_FIELDS = ("createdAt", "configurationVersion", "configurationId", "displayName", "runtimeId")

@dataclass(frozen=True)
class ConfigurationSnapshot:
    configuration_id: str
    configuration_version: str
    algorithm_version: str
    strategy_version: str
    data_policy_version: str
    timeframe_configuration: dict[str, Any]
    indicator_configuration: dict[str, Any]
    risk_configuration: dict[str, Any]
    execution_policy_version: str = "1.0.0"
    schema_version: str = CONFIGURATION_SCHEMA_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": self.schema_version,
            "configurationId": self.configuration_id,
            "configurationVersion": self.configuration_version,
            "algorithmVersion": self.algorithm_version,
            "strategyVersion": self.strategy_version,
            "dataPolicyVersion": self.data_policy_version,
            "timeframeConfiguration": self.timeframe_configuration,
            "indicatorConfiguration": self.indicator_configuration,
            "riskConfiguration": self.risk_configuration,
            "executionPolicyVersion": self.execution_policy_version,
        }

    def hash_input(self) -> dict[str, Any]:
        value = self.as_dict()
        return {field: value[field] for field in HASH_INCLUDED_FIELDS}

    @property
    def configuration_hash(self) -> str:
        return sha256_hex(self.hash_input())

    def validate(self) -> None:
        if self.schema_version != CONFIGURATION_SCHEMA_VERSION: raise ValueError("unsupported configuration schemaVersion")
        if not self.configuration_id or not self.configuration_version: raise ValueError("configuration identity is required")
        if not self.algorithm_version or not self.strategy_version or not self.data_policy_version: raise ValueError("version fields are required")
