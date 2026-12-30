"""
Deployment Correlator — Step 3.8 (Milestone 3.C)
===================================================
Computes time-delta between each incident and the nearest prior deployment
per implicated service, and boosts that service's probability in root-cause
analysis. This is the "full" version of Upgrade 4 (Deployment-Aware Detection).

Learning Objective: Temporal event correlation, windowed joins.

Usage:
    from deployment_correlator import DeploymentCorrelator

    correlator = DeploymentCorrelator()
    boosts = await correlator.compute_deployment_boosts(
        incident_id="...",
        candidate_services=["payment-service", "redis", "gateway"]
    )
"""

import logging
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from dotenv import load_dotenv
from sqlalchemy import select, and_

from models import AsyncSessionLocal, Incident, Deployment

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("deployment-correlator")

# Configuration
DEFAULT_WINDOW_HOURS = 24  # Look back window for deployments
MAX_BOOST = 0.3  # Maximum probability boost from deployment correlation
BOOST_DECAY_HOURS = 6  # Half-life of the boost (exponential decay)


class DeploymentCorrelator:
    """
    Correlates incidents with recent deployments to boost root-cause probabilities.

    For each candidate service in a root-cause analysis, finds the most recent
    deployment BEFORE the incident was detected, computes the time delta, and
    applies a confidence boost that decays exponentially with time.
    """

    def __init__(
        self,
        window_hours: int = DEFAULT_WINDOW_HOURS,
        max_boost: float = MAX_BOOST,
        boost_decay_hours: float = BOOST_DECAY_HOURS,
    ):
        self.window_hours = window_hours
        self.max_boost = max_boost
        self.boost_decay_hours = boost_decay_hours

    async def get_recent_deployments(
        self,
        service_name: str,
        before_timestamp: datetime,
        session,
    ) -> list[Deployment]:
        """
        Get all deployments for a service that occurred before the given timestamp,
        within the lookback window.
        """
        window_start = before_timestamp - timedelta(hours=self.window_hours)

        stmt = select(Deployment).where(
            and_(
                Deployment.service_name == service_name,
                Deployment.deployed_at < before_timestamp,
                Deployment.deployed_at >= window_start,
            )
        ).order_by(Deployment.deployed_at.desc())

        result = await session.execute(stmt)
        return result.scalars().all()

    async def get_nearest_prior_deployment(
        self,
        service_name: str,
        before_timestamp: datetime,
        session,
    ) -> Optional[Deployment]:
        """
        Get the single most recent deployment for a service before the given timestamp.
        Returns None if no deployment found in the window.
        """
        deployments = await self.get_recent_deployments(service_name, before_timestamp, session)
        return deployments[0] if deployments else None

    def compute_boost(self, time_delta_hours: float) -> float:
        """
        Compute deployment boost based on time since deployment.

        Uses exponential decay: boost = max_boost * exp(-ln(2) * hours / half_life)
        This means the boost halves every `boost_decay_hours` hours.
        """
        if time_delta_hours <= 0:
            return 0.0
        if time_delta_hours > self.window_hours:
            return 0.0

        import math
        decay_factor = math.exp(-math.log(2) * time_delta_hours / self.boost_decay_hours)
        return self.max_boost * decay_factor

    async def compute_deployment_boosts(
        self,
        incident_id: UUID,
        candidate_services: list[str],
        session,
    ) -> dict[str, dict]:
        """
        Compute deployment correlation boosts for a list of candidate services
        for a given incident.

        Returns a dict mapping service_name -> {
            "deployment_id": UUID | None,
            "deployment_version": str | None,
            "deployed_at": datetime | None,
            "time_delta_hours": float | None,
            "boost": float,
            "has_recent_deployment": bool,
        }
        """
        # Get the incident to find its detected_at timestamp
        incident = await session.get(Incident, incident_id)
        if incident is None:
            raise ValueError(f"Incident {incident_id} not found")

        incident_time = incident.detected_at

        boosts = {}

        for service in candidate_services:
            # Find nearest prior deployment
            deployment = await self.get_nearest_prior_deployment(
                service, incident_time, session
            )

            if deployment is not None:
                time_delta = incident_time - deployment.deployed_at
                time_delta_hours = time_delta.total_seconds() / 3600
                boost = self.compute_boost(time_delta_hours)

                boosts[service] = {
                    "deployment_id": str(deployment.id),
                    "deployment_version": deployment.version,
                    "deployed_at": deployment.deployed_at.isoformat(),
                    "time_delta_hours": round(time_delta_hours, 2),
                    "boost": round(boost, 4),
                    "has_recent_deployment": True,
                }
            else:
                boosts[service] = {
                    "deployment_id": None,
                    "deployment_version": None,
                    "deployed_at": None,
                    "time_delta_hours": None,
                    "boost": 0.0,
                    "has_recent_deployment": False,
                }

        return boosts

    async def apply_boosts_to_ranked_causes(
        self,
        incident_id: UUID,
        ranked_causes: list[dict],
        session,
    ) -> list[dict]:
        """
        Apply deployment boosts to an existing ranked causes list from
        rule-based or ML-based root cause analysis.

        Returns a new ranked list with adjusted probabilities and deployment
        info added to each cause.
        """
        candidate_services = [cause["service_name"] for cause in ranked_causes]
        boosts = await self.compute_deployment_boosts(incident_id, candidate_services, session)

        boosted_causes = []
        for cause in ranked_causes:
            service = cause["service_name"]
            boost_info = boosts.get(service, {})
            original_prob = cause.get("probability", 0.0)
            boost = boost_info.get("boost", 0.0)

            # Apply boost (cap at 0.95)
            boosted_prob = min(original_prob + boost, 0.95)

            boosted_cause = {
                **cause,
                "probability": round(boosted_prob, 2),
                "deployment_correlation": {
                    "has_recent_deployment": boost_info.get("has_recent_deployment", False),
                    "deployment_id": boost_info.get("deployment_id"),
                    "deployment_version": boost_info.get("deployment_version"),
                    "time_delta_hours": boost_info.get("time_delta_hours"),
                    "boost_applied": round(boost, 4),
                },
            }
            boosted_causes.append(boosted_cause)

        # Re-sort by boosted probability
        boosted_causes.sort(key=lambda c: c["probability"], reverse=True)

        return boosted_causes


async def get_deployment_correlation_summary(
    incident_id: UUID,
    session,
) -> dict:
    """
    Get a summary of all recent deployments around an incident's time,
    across all services. Useful for dashboard display.
    """
    incident = await session.get(Incident, incident_id)
    if incident is None:
        raise ValueError(f"Incident {incident_id} not found")

    incident_time = incident.detected_at
    window_start = incident_time - timedelta(hours=DEFAULT_WINDOW_HOURS)

    # Get all deployments in the window
    stmt = select(Deployment).where(
        and_(
            Deployment.deployed_at >= window_start,
            Deployment.deployed_at <= incident_time,
        )
    ).order_by(Deployment.deployed_at.desc())

    result = await session.execute(stmt)
    deployments = result.scalars().all()

    return {
        "incident_id": str(incident_id),
        "incident_detected_at": incident_time.isoformat(),
        "window_start": window_start.isoformat(),
        "deployments_in_window": [
            {
                "service_name": d.service_name,
                "version": d.version,
                "deployed_at": d.deployed_at.isoformat(),
                "hours_before_incident": round(
                    (incident_time - d.deployed_at).total_seconds() / 3600, 2
                ),
            }
            for d in deployments
        ],
    }


# Convenience function for standalone use
async def correlate_incident_with_deployments(
    incident_id: UUID,
    candidate_services: list[str],
) -> dict[str, dict]:
    """
    Standalone function to compute deployment boosts for an incident.
    Creates its own session.
    """
    async with AsyncSessionLocal() as session:
        correlator = DeploymentCorrelator()
        return await correlator.compute_deployment_boosts(
            incident_id, candidate_services, session
        )


if __name__ == "__main__":
    import asyncio
    import sys
    from uuid import UUID as UUIDType

    async def main():
        if len(sys.argv) < 3:
            print("Usage: python deployment_correlator.py <incident_id> <service1> [service2] ...")
            sys.exit(1)

        incident_id = UUIDType(sys.argv[1])
        candidate_services = sys.argv[2:]

        boosts = await correlate_incident_with_deployments(incident_id, candidate_services)

        print(f"\nDeployment correlation for incident {incident_id}:")
        print("-" * 80)
        for service, info in boosts.items():
            if info["has_recent_deployment"]:
                print(f"  {service}:")
                print(f"    Deployment: {info['deployment_version']} ({info['deployment_id'][:8]})")
                print(f"    Deployed:   {info['deployed_at']}")
                print(f"    Delta:      {info['time_delta_hours']:.2f} hours")
                print(f"    Boost:      {info['boost']:.4f}")
            else:
                print(f"  {service}: No recent deployment in window")

        # Also show summary
        async with AsyncSessionLocal() as session:
            summary = await get_deployment_correlation_summary(incident_id, session)
            print(f"\nAll deployments in window:")
            for d in summary["deployments_in_window"]:
                print(f"  {d['service_name']} v{d['version']} ({d['hours_before_incident']:.1f}h before)")

    asyncio.run(main())