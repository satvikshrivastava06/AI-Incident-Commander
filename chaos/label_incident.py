"""
Label Incident — Milestone 3.A (Step 3.2)
===========================================
Automatically tags incidents with the ground-truth root cause when
deliberate fault injection is performed.

This is the "Supervised Learning" part of the pipeline:
1. The user runs a chaos script (e.g., kill_pod.py for 'payment-service').
2. The anomaly detector eventually creates an Incident.
3. This script finds the most recent incident and labels its
   'confirmed_root_cause' as 'payment-service'.

This creates the labeled dataset required to train the XGBoost
and LightGBM models in the next steps.

Learning Objective:
  How supervised datasets get created in practice.
"""

import asyncio
import os
import sys
import argparse
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.incident_engine.models import AsyncSessionLocal, Incident

async def label_latest_incident(root_cause_service: str):
    """
    Finds the most recently created open incident and marks its
    confirmed root cause as the specified service.
    """
    async with AsyncSessionLocal() as session:
        # 1. Find the most recent open incident
        # We assume that since we just ran a chaos script, the latest
        # incident created is the one resulting from our injection.
        stmt = (
            select(Incident)
            .where(Incident.status == "open")
            .order_by(Incident.created_at.desc())
            .limit(1)
        )
        result = await session.execute(stmt)
        incident = result.scalar_one_or_none()

        if not incident:
            print("❌ Error: No open incidents found. Did the anomaly detector trigger?")
            return False

        print(f"🎯 Found incident: {incident.id} ('{incident.title}')")
        print(f"🏷️  Labeling root cause as: {root_cause_service}")

        # 2. Update the root cause
        incident.confirmed_root_cause = root_cause_service

        # Optionally mark as 'resolved' or 'labeled' to avoid double-counting
        # incident.status = "labeled"

        await session.commit()
        print("✅ Incident successfully labeled.")
        return True

def main():
    parser = argparse.ArgumentParser(description="Label an incident with ground-truth root cause.")
    parser.add_argument(
        "--service",
        required=True,
        help="The service that was deliberately failed (the ground truth root cause)"
    )
    args = parser.parse_args()

    try:
        asyncio.run(label_latest_incident(args.service))
    except Exception as e:
        print(f"❌ Failed to label incident: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
