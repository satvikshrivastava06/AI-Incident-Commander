"""
Counterfactual Causal Queries — Step 3.7
=========================================
Runs DoWhy and EconML counterfactual queries against real (and synthetic)
incident data to answer questions like:

  "Would the payment failure have happened IF Redis hadn't crashed?"
  "How much worse would the outage have been if we had fewer replicas?"
  "What is the heterogeneous treatment effect of Postgres degradation
   across different service configurations?"

Why counterfactual queries matter for incident response
-------------------------------------------------------
Traditional root cause analysis (Steps 3.1–3.5) tells you WHAT caused
an incident.  Counterfactual analysis tells you WHETHER that cause was
NECESSARY — a fundamentally different and more actionable question.

Consider: Redis and Postgres both degrade during an incident.
- Correlation says both are implicated.
- The ML model (XGBoost) says Redis has higher probability.
- But the counterfactual question is: "If ONLY Redis had been healthy
  (everything else the same), would the incident have happened?"

If the answer is "yes, the incident would have happened anyway (because
Postgres was also degraded and sufficient to cause it alone)," then
fixing Redis first is the WRONG prioritization.

Counterfactual estimation techniques used here:
1. DoWhy's built-in counterfactual estimator (backdoor method)
2. EconML's Doubly Robust Learner (for heterogeneous treatment effects)
3. EconML's CausalForestDML (non-parametric, handles non-linearity)

Learning Objective:
  Counterfactual estimation techniques; DoWhy + EconML integration;
  heterogeneous treatment effects; the difference between ATE and CATE.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:
    import dowhy
    from dowhy import CausalModel
    DOWHY_AVAILABLE = True
except ImportError:
    DOWHY_AVAILABLE = False

try:
    from econml.dr import DRLearner
    from econml.dml import CausalForestDML
    from sklearn.ensemble import GradientBoostingRegressor, GradientBoostingClassifier
    from sklearn.linear_model import LassoCV
    ECONML_AVAILABLE = True
except ImportError:
    ECONML_AVAILABLE = False

from scm import StructuralCausalModel, build_default_scm

logger = logging.getLogger("causal-counterfactual")


@dataclass
class CounterfactualResult:
    """
    Result of a counterfactual query.

    Attributes
    ----------
    question : str
        The counterfactual question in natural language.
    treatment : str
        The intervention variable.
    outcome : str
        The outcome variable.
    factual_outcome : float
        What actually happened (observed outcome).
    counterfactual_outcome : float
        What WOULD have happened under the counterfactual scenario.
    causal_effect : float
        Difference: factual - counterfactual.
    was_necessary : bool
        Was the treatment necessary for the outcome?
        True if removing the treatment changes the outcome significantly.
    confidence : str
        "high", "medium", or "low" based on refutation tests.
    method : str
        Estimation method used.
    details : dict
        Additional method-specific details.
    """
    question: str
    treatment: str
    outcome: str
    factual_outcome: float
    counterfactual_outcome: float
    causal_effect: float
    was_necessary: bool
    confidence: str
    method: str
    details: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "treatment": self.treatment,
            "outcome": self.outcome,
            "factual_outcome": round(self.factual_outcome, 4),
            "counterfactual_outcome": round(self.counterfactual_outcome, 4),
            "causal_effect": round(self.causal_effect, 4),
            "was_necessary": self.was_necessary,
            "confidence": self.confidence,
            "method": self.method,
            "details": self.details,
        }


class CounterfactualQueryEngine:
    """
    Runs counterfactual queries against incident data using the
    Structural Causal Model from Step 3.6.

    The engine supports three levels of analysis:

    1. **ATE (Average Treatment Effect)** via DoWhy:
       "On average, how much does Redis degradation affect system health?"
       → One number summarizing the population-level effect.

    2. **CATE (Conditional Average Treatment Effect)** via EconML:
       "How does the effect of Redis degradation VARY depending on
       whether Postgres is also degraded?"
       → Different effects for different subpopulations.

    3. **Individual Counterfactual** via DoWhy:
       "For THIS specific incident, would the outcome have been
       different if Redis hadn't crashed?"
       → An answer for one specific data point.
    """

    def __init__(self, scm: Optional[StructuralCausalModel] = None):
        self.scm = scm or build_default_scm()
        self._cached_models: Dict[str, Any] = {}
        logger.info("CounterfactualQueryEngine initialized")

    # ── ATE: Average Treatment Effect (DoWhy) ──────────────────────────

    def estimate_ate(
        self,
        data: pd.DataFrame,
        treatment: str,
        outcome: str,
        method: str = "backdoor.linear_regression",
    ) -> CounterfactualResult:
        """
        Estimate the Average Treatment Effect (ATE) using DoWhy.

        ATE answers: "On average across ALL observations, what is the
        causal effect of <treatment> on <outcome>?"

        This is the simplest causal question.  It gives one number.
        Useful as a first pass: "Does Redis degradation matter AT ALL?"

        Parameters
        ----------
        data : pd.DataFrame
            Observational data with treatment and outcome columns.
        treatment : str
            Treatment variable (e.g., "redis_degraded").
        outcome : str
            Outcome variable (e.g., "system_health").
        method : str
            DoWhy estimation method.

        Returns
        -------
        CounterfactualResult
        """
        if not DOWHY_AVAILABLE:
            raise ImportError("DoWhy is required for ATE estimation. Run: pip install dowhy")

        result = self.scm.identify_and_estimate(
            data=data,
            treatment=treatment,
            outcome=outcome,
            method_name=method,
        )

        causal_effect = result["causal_effect"]

        # Compute factual and counterfactual outcomes
        treated = data[data[treatment] == 1]
        untreated = data[data[treatment] == 0]
        factual_mean = treated[outcome].mean() if len(treated) > 0 else data[outcome].mean()
        counterfactual_mean = factual_mean - causal_effect

        # Determine if the effect is necessary
        # An effect is "necessary" if the ATE is large enough to
        # meaningfully change the outcome.
        necessity_threshold = data[outcome].std() * 0.5
        was_necessary = abs(causal_effect) > necessity_threshold

        # Confidence based on refutation results
        confidence = "high"
        for ref in result.get("refutations", []):
            if "error" in ref:
                confidence = "medium"
            elif abs(ref.get("new_effect", causal_effect) - causal_effect) > abs(causal_effect) * 0.2:
                confidence = "low"

        return CounterfactualResult(
            question=f"What is the average causal effect of {treatment} on {outcome}?",
            treatment=treatment,
            outcome=outcome,
            factual_outcome=round(factual_mean, 4),
            counterfactual_outcome=round(counterfactual_mean, 4),
            causal_effect=round(causal_effect, 4),
            was_necessary=was_necessary,
            confidence=confidence,
            method=f"DoWhy ATE ({method})",
            details={
                "estimand": result.get("estimand", ""),
                "refutations": result.get("refutations", []),
                "interpretation": result.get("interpretation", ""),
                "n_treated": int(len(treated)),
                "n_untreated": int(len(untreated)),
            },
        )

    # ── CATE: Conditional Average Treatment Effect (EconML) ────────────

    def estimate_cate(
        self,
        data: pd.DataFrame,
        treatment: str,
        outcome: str,
        effect_modifiers: Optional[List[str]] = None,
        method: str = "dr_learner",
    ) -> CounterfactualResult:
        """
        Estimate the Conditional Average Treatment Effect (CATE) using
        EconML.

        CATE answers: "How does the effect of <treatment> on <outcome>
        VARY depending on <effect_modifiers>?"

        This is more nuanced than ATE: the effect of Redis degradation
        might be larger when Postgres is ALSO degraded (compounding
        failure), or smaller when the system has high replica counts
        (resilience).

        Parameters
        ----------
        data : pd.DataFrame
            Observational data.
        treatment : str
            Treatment variable (binary: 0/1).
        outcome : str
            Outcome variable (continuous).
        effect_modifiers : list of str, optional
            Variables that might moderate the treatment effect.
            Defaults to other service latency columns.
        method : str
            "dr_learner" (Doubly Robust Learner) or "causal_forest"
            (CausalForestDML).

        Returns
        -------
        CounterfactualResult
        """
        if not ECONML_AVAILABLE:
            raise ImportError(
                "EconML is required for CATE estimation. Run: pip install econml"
            )

        # Sanitize column names
        data_clean = data.copy()
        data_clean.columns = [c.replace("-", "_") for c in data_clean.columns]

        # Determine effect modifiers (confounders / effect moderators)
        if effect_modifiers is None:
            # Use all service latency columns as potential modifiers
            service_cols = [
                c for c in data_clean.columns
                if c not in [treatment, outcome, "is_incident"]
                and not c.endswith("_degraded")
            ]
            effect_modifiers = service_cols[:5]  # Limit for computational efficiency

        # Prepare data matrices
        Y = data_clean[outcome].values                     # Outcome
        T = data_clean[treatment].values.astype(float)     # Treatment
        X = data_clean[effect_modifiers].values             # Effect modifiers
        W = None  # No additional confounders beyond the graph

        if method == "dr_learner":
            est = DRLearner(
                model_regression=GradientBoostingRegressor(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                model_propensity=GradientBoostingClassifier(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                model_final=LassoCV(cv=3),
                cv=3,
                random_state=42,
            )
            method_label = "EconML Doubly Robust Learner"

        elif method == "causal_forest":
            est = CausalForestDML(
                model_y=GradientBoostingRegressor(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                model_t=GradientBoostingClassifier(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                n_estimators=200,
                max_depth=5,
                random_state=42,
                cv=3,
            )
            method_label = "EconML Causal Forest DML"

        else:
            raise ValueError(f"Unknown CATE method: {method}. Choose 'dr_learner' or 'causal_forest'.")

        logger.info("Fitting %s model for CATE estimation...", method_label)
        est.fit(Y, T, X=X, W=W)

        # Get individual treatment effects
        cate_estimates = est.effect(X)
        ate_estimate = float(np.mean(cate_estimates))

        # Confidence interval for ATE
        try:
            ate_inference = est.effect_inference(X)
            ci_lower = float(np.mean(ate_inference.conf_int()[0]))
            ci_upper = float(np.mean(ate_inference.conf_int()[1]))
            ci_available = True
        except Exception as e:
            logger.warning("Could not compute confidence intervals: %s", e)
            ci_lower = ate_estimate - abs(ate_estimate) * 0.2
            ci_upper = ate_estimate + abs(ate_estimate) * 0.2
            ci_available = False

        # Heterogeneity analysis: how much does the effect vary?
        cate_std = float(np.std(cate_estimates))
        is_heterogeneous = cate_std > abs(ate_estimate) * 0.3

        # Compute factual/counterfactual outcomes
        treated_mask = T == 1
        factual_mean = float(Y[treated_mask].mean()) if treated_mask.any() else float(Y.mean())
        counterfactual_mean = factual_mean - ate_estimate

        # Necessity check
        was_necessary = abs(ate_estimate) > np.std(Y) * 0.5

        # Confidence based on CI width and heterogeneity
        ci_width = ci_upper - ci_lower
        if ci_available and ci_width < abs(ate_estimate) * 0.5:
            confidence = "high"
        elif ci_available and ci_width < abs(ate_estimate):
            confidence = "medium"
        else:
            confidence = "low"

        return CounterfactualResult(
            question=(
                f"How does the effect of {treatment} on {outcome} "
                f"vary across different conditions?"
            ),
            treatment=treatment,
            outcome=outcome,
            factual_outcome=round(factual_mean, 4),
            counterfactual_outcome=round(counterfactual_mean, 4),
            causal_effect=round(ate_estimate, 4),
            was_necessary=was_necessary,
            confidence=confidence,
            method=method_label,
            details={
                "ate": round(ate_estimate, 4),
                "cate_std": round(cate_std, 4),
                "is_heterogeneous": is_heterogeneous,
                "confidence_interval": {
                    "lower": round(ci_lower, 4),
                    "upper": round(ci_upper, 4),
                    "available": ci_available,
                },
                "effect_modifiers": effect_modifiers,
                "n_samples": int(len(Y)),
                "n_treated": int(treated_mask.sum()),
                "interpretation": (
                    f"The average effect is {ate_estimate:.2f}. "
                    f"{'The effect is heterogeneous — it varies significantly '
                     'across different conditions.' if is_heterogeneous else
                     'The effect is relatively homogeneous across conditions.'}"
                ),
            },
        )

    # ── Individual Counterfactual Query ─────────────────────────────────

    def query_individual_counterfactual(
        self,
        data: pd.DataFrame,
        incident_index: int,
        treatment: str,
        outcome: str,
        counterfactual_treatment_value: float = 0.0,
    ) -> CounterfactualResult:
        """
        Answer a counterfactual question for a SPECIFIC incident.

        "For incident #42, would the system health have been different
        if Redis hadn't been degraded?"

        This uses the estimated ATE applied to the individual observation.
        A more sophisticated approach would use the CATE for the
        individual's specific context, which we do if EconML is available.

        Parameters
        ----------
        data : pd.DataFrame
            Full dataset.
        incident_index : int
            Index of the specific incident to query.
        treatment : str
            Treatment variable.
        outcome : str
            Outcome variable.
        counterfactual_treatment_value : float
            What the treatment would have been in the counterfactual
            world (typically 0 = "hadn't happened").

        Returns
        -------
        CounterfactualResult
        """
        if incident_index >= len(data):
            raise IndexError(
                f"Incident index {incident_index} out of range "
                f"(dataset has {len(data)} rows)"
            )

        # Sanitize
        data_clean = data.copy()
        data_clean.columns = [c.replace("-", "_") for c in data_clean.columns]

        observation = data_clean.iloc[incident_index]
        factual_treatment = float(observation[treatment])
        factual_outcome = float(observation[outcome])

        # Estimate ATE first
        ate_result = self.estimate_ate(data_clean, treatment, outcome)
        ate = ate_result.causal_effect

        # If EconML is available, use CATE for a more personalized estimate
        if ECONML_AVAILABLE:
            service_cols = [
                c for c in data_clean.columns
                if c not in [treatment, outcome, "is_incident"]
                and not c.endswith("_degraded")
            ]
            effect_modifiers = service_cols[:5]

            Y = data_clean[outcome].values
            T = data_clean[treatment].values.astype(float)
            X = data_clean[effect_modifiers].values

            est = DRLearner(
                model_regression=GradientBoostingRegressor(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                model_propensity=GradientBoostingClassifier(
                    n_estimators=100, max_depth=3, random_state=42
                ),
                model_final=LassoCV(cv=3),
                cv=3,
                random_state=42,
            )
            est.fit(Y, T, X=X)

            # Individual CATE
            individual_x = X[incident_index:incident_index + 1]
            individual_cate = float(est.effect(individual_x)[0])
            method_used = "EconML Individual CATE (DRLearner)"
            causal_effect = individual_cate
        else:
            method_used = "DoWhy ATE (applied to individual)"
            causal_effect = ate

        # Counterfactual outcome:
        # If treatment was 1 (degraded) and counterfactual is 0 (not degraded),
        # the outcome would have been better by the causal effect.
        treatment_diff = counterfactual_treatment_value - factual_treatment
        counterfactual_outcome = factual_outcome - (causal_effect * treatment_diff)

        # Was the treatment necessary for this outcome?
        outcome_change = abs(counterfactual_outcome - factual_outcome)
        was_necessary = outcome_change > abs(factual_outcome) * 0.1

        question = (
            f"For incident #{incident_index}: if {treatment} had been "
            f"{counterfactual_treatment_value} instead of {factual_treatment}, "
            f"what would {outcome} have been?"
        )

        return CounterfactualResult(
            question=question,
            treatment=treatment,
            outcome=outcome,
            factual_outcome=round(factual_outcome, 4),
            counterfactual_outcome=round(counterfactual_outcome, 4),
            causal_effect=round(causal_effect, 4),
            was_necessary=was_necessary,
            confidence="medium",  # Individual counterfactuals are inherently uncertain
            method=method_used,
            details={
                "incident_index": incident_index,
                "factual_treatment": factual_treatment,
                "counterfactual_treatment": counterfactual_treatment_value,
                "outcome_change": round(outcome_change, 4),
                "ate_for_reference": round(ate, 4),
                "interpretation": (
                    f"Factual: {outcome}={factual_outcome:.2f} when "
                    f"{treatment}={factual_treatment:.0f}. "
                    f"Counterfactual: {outcome} would have been "
                    f"{counterfactual_outcome:.2f} if {treatment} had been "
                    f"{counterfactual_treatment_value:.0f}. "
                    f"{'The treatment was NECESSARY for the outcome.' if was_necessary else 'The treatment was NOT necessary — the outcome would have been similar regardless.'}"
                ),
            },
        )

    # ── Batch Counterfactual Analysis ──────────────────────────────────

    def analyze_incident_counterfactuals(
        self,
        data: pd.DataFrame,
        fault_services: Optional[List[str]] = None,
        outcome: str = "system_health",
    ) -> Dict[str, Any]:
        """
        Run a comprehensive counterfactual analysis across all potential
        root cause services.

        For each fault service, answers:
        1. ATE: "On average, how much does this service's degradation
           affect system health?"
        2. CATE: "Does the effect vary across conditions?"
        3. Necessity: "Is this service's health NECESSARY for good
           system health?"

        This provides the full picture for incident prioritization.

        Parameters
        ----------
        data : pd.DataFrame
            Incident dataset from scm.generate_incident_dataset().
        fault_services : list of str, optional
            Services to analyze. Defaults to ["redis", "postgres"].
        outcome : str
            Outcome variable name.

        Returns
        -------
        dict
            Comprehensive analysis results.
        """
        if fault_services is None:
            fault_services = ["redis", "postgres"]

        results = {}
        rankings = []

        for service in fault_services:
            treatment = f"{service}_degraded"
            if treatment not in data.columns:
                logger.warning("Treatment '%s' not found in data columns", treatment)
                continue

            logger.info("Analyzing counterfactuals for: %s", service)
            service_results = {}

            # 1. ATE via DoWhy
            try:
                ate_result = self.estimate_ate(data, treatment, outcome)
                service_results["ate"] = ate_result.to_dict()
                rankings.append({
                    "service": service,
                    "causal_effect": ate_result.causal_effect,
                    "was_necessary": ate_result.was_necessary,
                    "confidence": ate_result.confidence,
                })
            except Exception as e:
                logger.error("ATE estimation failed for %s: %s", service, e)
                service_results["ate"] = {"error": str(e)}

            # 2. CATE via EconML (if available)
            if ECONML_AVAILABLE:
                try:
                    cate_result = self.estimate_cate(
                        data, treatment, outcome, method="dr_learner"
                    )
                    service_results["cate"] = cate_result.to_dict()
                except Exception as e:
                    logger.error("CATE estimation failed for %s: %s", service, e)
                    service_results["cate"] = {"error": str(e)}
            else:
                service_results["cate"] = {"error": "EconML not installed"}

            # 3. Individual counterfactual for the worst incident
            try:
                # Find the incident with the worst outcome where this
                # service was degraded
                degraded_mask = data[treatment] == 1
                if degraded_mask.any():
                    worst_idx = int(data.loc[degraded_mask, outcome].idxmin())
                    individual_result = self.query_individual_counterfactual(
                        data, worst_idx, treatment, outcome
                    )
                    service_results["worst_case_counterfactual"] = individual_result.to_dict()
            except Exception as e:
                logger.error("Individual counterfactual failed for %s: %s", service, e)
                service_results["worst_case_counterfactual"] = {"error": str(e)}

            results[service] = service_results

        # Rank services by causal impact magnitude
        rankings.sort(key=lambda x: abs(x["causal_effect"]), reverse=True)

        return {
            "services": results,
            "rankings": rankings,
            "summary": {
                "most_impactful": rankings[0]["service"] if rankings else None,
                "necessary_causes": [
                    r["service"] for r in rankings if r["was_necessary"]
                ],
                "analysis_type": "counterfactual",
                "n_samples": len(data),
                "outcome_variable": outcome,
            },
        }


# ── Main ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 3.7 — Counterfactual Causal Queries")
    print("=" * 70)

    # 1. Build SCM and generate data
    print("\n📊 Building SCM and generating incident dataset...")
    scm = build_default_scm()
    data = scm.generate_incident_dataset(
        n_normal=700,
        n_incidents=300,
        fault_services=["redis", "postgres"],
        random_state=42,
    )
    print(f"   Dataset shape: {data.shape}")
    print(f"   Incidents: {data['is_incident'].sum()}")
    print(f"   Redis degraded: {data['redis_degraded'].sum()}")
    print(f"   Postgres degraded: {data['postgres_degraded'].sum()}")

    # 2. Initialize the query engine
    engine = CounterfactualQueryEngine(scm)

    # ── Query 1: Average Treatment Effect ──────────────────────────────
    print("\n" + "=" * 70)
    print("QUERY 1: Average Treatment Effect (ATE)")
    print("=" * 70)

    if DOWHY_AVAILABLE:
        print("\n❓ Question: 'On average, how much does Redis degradation")
        print("              affect system health?'")
        ate_result = engine.estimate_ate(
            data, "redis_degraded", "system_health"
        )
        print(f"\n   📉 Causal Effect: {ate_result.causal_effect:.4f}")
        print(f"   📊 Factual outcome (when Redis degraded): {ate_result.factual_outcome:.2f}")
        print(f"   🔮 Counterfactual outcome (if Redis OK): {ate_result.counterfactual_outcome:.2f}")
        print(f"   ❗ Was Redis necessary for the outcome? {'YES' if ate_result.was_necessary else 'NO'}")
        print(f"   🎯 Confidence: {ate_result.confidence}")

        print("\n❓ Question: 'On average, how much does Postgres degradation")
        print("              affect system health?'")
        ate_pg = engine.estimate_ate(
            data, "postgres_degraded", "system_health"
        )
        print(f"\n   📉 Causal Effect: {ate_pg.causal_effect:.4f}")
        print(f"   ❗ Was Postgres necessary? {'YES' if ate_pg.was_necessary else 'NO'}")
        print(f"   🎯 Confidence: {ate_pg.confidence}")
    else:
        print("\n⚠️  DoWhy not installed. Skipping ATE estimation.")

    # ── Query 2: Conditional Average Treatment Effect ──────────────────
    print("\n" + "=" * 70)
    print("QUERY 2: Conditional Average Treatment Effect (CATE)")
    print("=" * 70)

    if ECONML_AVAILABLE:
        print("\n❓ Question: 'How does the effect of Redis degradation vary")
        print("              depending on other service conditions?'")
        cate_result = engine.estimate_cate(
            data, "redis_degraded", "system_health",
            method="dr_learner",
        )
        print(f"\n   📉 Average CATE: {cate_result.causal_effect:.4f}")
        print(f"   📊 CATE std dev: {cate_result.details['cate_std']:.4f}")
        print(f"   🔄 Heterogeneous? {'YES' if cate_result.details['is_heterogeneous'] else 'NO'}")
        ci = cate_result.details["confidence_interval"]
        print(f"   📏 95% CI: [{ci['lower']:.4f}, {ci['upper']:.4f}]")
        print(f"   🎯 Confidence: {cate_result.confidence}")
    else:
        print("\n⚠️  EconML not installed. Skipping CATE estimation.")

    # ── Query 3: Individual Counterfactual ─────────────────────────────
    print("\n" + "=" * 70)
    print("QUERY 3: Individual Counterfactual")
    print("=" * 70)

    if DOWHY_AVAILABLE:
        # Find a specific incident where Redis was degraded
        redis_incidents = data[data["redis_degraded"] == 1]
        if len(redis_incidents) > 0:
            worst_idx = int(redis_incidents["system_health"].idxmin())
            print(f"\n❓ Question: 'For incident #{worst_idx}, would system health")
            print("              have been different if Redis hadn't crashed?'")

            individual = engine.query_individual_counterfactual(
                data, worst_idx, "redis_degraded", "system_health",
                counterfactual_treatment_value=0.0,
            )
            print(f"\n   📉 Factual system health: {individual.factual_outcome:.2f}")
            print(f"   🔮 Counterfactual health: {individual.counterfactual_outcome:.2f}")
            print(f"   📊 Causal effect: {individual.causal_effect:.4f}")
            print(f"   ❗ Was Redis NECESSARY? {'YES' if individual.was_necessary else 'NO'}")
            print(f"   💬 {individual.details['interpretation']}")

    # ── Query 4: Comprehensive Analysis ────────────────────────────────
    print("\n" + "=" * 70)
    print("QUERY 4: Comprehensive Counterfactual Analysis")
    print("=" * 70)

    if DOWHY_AVAILABLE:
        print("\n🔬 Running comprehensive counterfactual analysis...")
        analysis = engine.analyze_incident_counterfactuals(data)

        print(f"\n📊 Rankings (by causal impact):")
        for rank in analysis["rankings"]:
            emoji = "🔴" if rank["was_necessary"] else "🟢"
            print(
                f"   {emoji} {rank['service']:<15s}  "
                f"effect={rank['causal_effect']:>8.4f}  "
                f"necessary={'YES' if rank['was_necessary'] else 'NO':<3s}  "
                f"confidence={rank['confidence']}"
            )

        summary = analysis["summary"]
        print(f"\n📋 Summary:")
        print(f"   Most impactful service: {summary['most_impactful']}")
        print(f"   Necessary causes: {summary['necessary_causes']}")
        print(f"   Total samples analyzed: {summary['n_samples']}")

    print("\n" + "=" * 70)
    print("✅ Step 3.7 complete!")
    print("=" * 70)
    print("\nMilestone 3.B — Causal Graph Layer (Upgrade 2) is DONE.")
    print("\nWhat you've learned:")
    print("  1. Structural Causal Models (SCMs) encode cause → effect")
    print("  2. DoWhy automates identification + estimation + refutation")
    print("  3. ATE gives population-level effects; CATE gives personalized ones")
    print("  4. Counterfactual queries answer 'would X have happened without Y?'")
    print("  5. Necessity testing tells you which causes MUST be fixed")
    print("\nNext: Milestone 3.C — Deployment-Aware Detection (Step 3.8)")

