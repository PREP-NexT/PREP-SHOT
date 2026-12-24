#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains the constraints and expressions related to
carbon emissions. The model computes the carbon emissions for each year, 
based on the sum of carbon emissions from each zone, and from each technology
as follows:

.. math::

    {\\rm{carbon}}_y=\\sum_{e\\in\\mathcal{E}}\\sum_{z\\in\\mathcal{Z}}
    \\sum_{m\\in\\mathcal{M}}\\sum_{h\\in\\mathcal{H}}
    \\left({{\\rm{CARBON}}}_{y,z,e}\\times 
    {\\rm{gen}}_{h,m,y,z,e}\\right)\\quad\\forall y

The calculated carbon emission for each year lower than its upper bound, as follows:

.. math::
    
    {\\rm{carbon}}_y\\le{\\overline{{\\rm{CARBON}}}}_y\\quad\\forall y

Note on internal numerical scaling and sparsity:
``model.carbon_breakdown``, ``model.carbon_capacity``, ``model.carbon``, and
``model.carbon_offset`` remain in physical tonnes of CO2 (``tCO2``), so
``cost.py`` and ``output_data.py`` require no unit conversion. For numerical
conditioning, emission-limit and positive-rate carbon-offset constraints are
internally scaled by ``model._emission_scale = 1e3`` (``ktCO2``). When a
model has more than 48 time steps (``len(hour) * len(month) > 48``), any
``(year, zone)`` participating in a finite emission cap or positive offset
limit is aggregated via a 3-level sparse reduction tree (24-step daily sum
-> 30-day monthly sum -> annual ``raw_em_kt`` variable, all in ``ktCO2``)
instead of a single ultra-dense constraint row, preserving sparse Cholesky
structure for interior-point / barrier solvers.

Duals of ``model.emission_limit_cons`` are in ``USD/ktCO2`` (NPV); divide by
``model._emission_scale`` (``1e3``) to obtain shadow carbon prices in
``USD/tCO2``.
"""
import numpy as np
import pyoptinterface as poi

from prepshot.utils import sparse_tupledict


class AddCo2EmissionConstraints:
    """Class for carbon emission constraints and calculations.
    """
    _EMISSION_SCALE = 1e3
    _SPARSE_TREE_THRESHOLD = 48
    _DAILY_CHUNK = 24
    _MONTHLY_CHUNK = 30

    def __init__(self, model : object) -> None:
        """Initialize the class.

        Parameters
        ----------
        model : object
            Model object depending on the solver.

        """
        self.model = model
        self._emission_scale = self._EMISSION_SCALE
        model._emission_scale = self._emission_scale
        inv_scale = 1.0 / self._emission_scale

        model.carbon_offset = model.add_variables(
            model.year, model.zone, lb=0
        )
        model.carbon_breakdown = sparse_tupledict(
            model.active_yzt, self.carbon_breakdown
        )
        model.carbon_capacity = poi.make_tupledict(
            model.year, model.zone,
            rule=self.emission_calc_by_zone_rule
        )
        model.carbon = poi.make_tupledict(
            model.year,
            rule=self.emission_calc_rule
        )

        # Parse finite emission limit rows first so we know which (y, z)
        # pairs actually participate in constraints.
        emission_limits_df = model.params.get('carbon_emission_limit')
        raw_rows = (
            emission_limits_df.iterrows()
            if hasattr(emission_limits_df, 'iterrows')
            else []
        )
        active_limits = []
        needed_yz = set()
        for _, lr in raw_rows:
            val = float(lr['value'])
            if np.isinf(val):
                continue
            member_zones = [
                z.strip() for z in str(lr['zones']).split(',') if z.strip()
            ]
            if not member_zones:
                continue
            y = lr['year']
            active_limits.append((lr['limit_id'], y, val, member_zones))
            for z in member_zones:
                needed_yz.add((y, z))

        offset_limits = model.params.get('carbon_offset_limit') or {}
        for y in model.year:
            for z in model.zone:
                if float(offset_limits.get((z, y), 0.0) or 0.0) > 0.0:
                    needed_yz.add((y, z))

        # When > 48 time steps are modeled, build a 3-level sparse reduction
        # tree (24-step daily -> 30-day monthly -> annual ktCO2) for each
        # constrained (y, z) to avoid ultra-dense 8,760h rows.
        time_steps = [(h, m) for m in model.month for h in model.hour]
        self._raw_em_kt = {}
        if len(time_steps) > self._SPARSE_TREE_THRESHOLD and needed_yz:
            self._build_sparse_emission_tree(time_steps, needed_yz)
        model._co2_raw_em_kt = self._raw_em_kt

        # Carbon emission limits: one row per finite (limit_id, year) in
        # policy_carbon_emission_limit.csv, scaled to ktCO2.
        emission_limit_cons = {}
        for limit_id, y, val, member_zones in active_limits:
            if self._raw_em_kt:
                lhs = poi.ExprBuilder()
                for z in member_zones:
                    raw_var = self._raw_em_kt.get((y, z))
                    if raw_var is not None:
                        lhs += raw_var
                    lhs -= inv_scale * model.carbon_offset[y, z]
                lhs -= val * inv_scale
            else:
                lhs = (
                    poi.quicksum(
                        model.carbon_capacity[y, z] for z in member_zones
                    ) * inv_scale
                    - val * inv_scale
                )
            con = model.add_linear_constraint(
                lhs, poi.Leq, 0,
                name=f"emission_limit_{limit_id}_{y}",
            )
            emission_limit_cons[(limit_id, y)] = con
        model.emission_limit_cons = emission_limit_cons

        model.carbon_offset_limit_cons = poi.make_tupledict(
            model.year, model.zone,
            rule=self.carbon_offset_limit_rule
        )

    def _build_sparse_emission_tree(
        self, time_steps : list, needed_yz : set
    ) -> None:
        """Build 3-level sparse ktCO2 reduction tree for constrained ``(y, z)``.

        Levels:
        1. Daily aggregation: chunks of 24 time steps -> ``day_var`` (ktCO2).
        2. Monthly aggregation: chunks of 30 daily vars -> ``month_var`` (ktCO2).
        3. Annual aggregation: sum of monthly vars -> ``raw_em_var`` (ktCO2).
        """
        model = self.model
        ef_map = model.params['emission_factor']
        w = model.params['weight']
        scale = self._emission_scale

        for y, z in sorted(needed_yz):
            emitting = []
            for te in model.zone_techs.get(z, []):
                ef = ef_map[te, y]
                if ef != 0.0:
                    emitting.append((te, ef / (w * scale)))
            if not emitting:
                self._raw_em_kt[(y, z)] = None
                continue

            var_lb = 0.0 if all(c >= 0.0 for _, c in emitting) else -np.inf

            # Level 1: 24-step daily aggregation
            daily_vars = []
            for start in range(0, len(time_steps), self._DAILY_CHUNK):
                chunk = time_steps[start:start + self._DAILY_CHUNK]
                d_var = model.add_variable(lb=var_lb)
                expr = poi.ExprBuilder()
                for h, m in chunk:
                    for te, coeff in emitting:
                        expr += coeff * model.gen[h, m, y, z, te]
                expr -= d_var
                model.add_linear_constraint(expr, poi.Eq, 0)
                daily_vars.append(d_var)

            # Level 2: 30-day monthly aggregation
            monthly_vars = []
            for start in range(0, len(daily_vars), self._MONTHLY_CHUNK):
                chunk = daily_vars[start:start + self._MONTHLY_CHUNK]
                m_var = model.add_variable(lb=var_lb)
                expr = poi.quicksum(chunk)
                expr -= m_var
                model.add_linear_constraint(expr, poi.Eq, 0)
                monthly_vars.append(m_var)

            # Level 3: annual zonal raw emission (ktCO2)
            raw_em_var = model.add_variable(lb=var_lb)
            expr = poi.quicksum(monthly_vars)
            expr -= raw_em_var
            model.add_linear_constraint(expr, poi.Eq, 0)
            self._raw_em_kt[(y, z)] = raw_em_var

    def emission_calc_rule(self, y : int) -> poi.ConstraintIndex:
        """Calculation of annual carbon emission across all zones and
        technologies.

        Parameters
        ----------
        y : int
            Planned year.

        Returns
        -------
        poi.ConstraintIndex
            A constraint of the model.
        """
        model = self.model
        return poi.quicksum(
            model.carbon_capacity[y, z] for z in model.zone
        )

    def emission_calc_by_zone_rule(
        self, y : int, z : str
    ) -> poi.ExprBuilder:
        """Calculation of annual net carbon emissions by zone, after subtracting
        purchased carbon offsets.

        Parameters
        ----------
        y : int
            Planned year.
        z : str
            Zone.

        Returns
        -------
        poi.ExprBuilder
            An expression for net zonal emissions.
        """
        model = self.model
        return (
            poi.quicksum(
                model.carbon_breakdown[y, z, te]
                for te in model.zone_techs.get(z, [])
            )
            - model.carbon_offset[y, z]
        )

    def carbon_offset_limit_rule(
        self, y : int, z : str
    ) -> poi.ConstraintIndex:
        """Limit purchased carbon offsets to a fraction of raw zonal emissions.

        ``carbon_offset[y,z] <= rate * raw_emissions[y,z]``

        where ``raw_emissions = carbon_capacity + carbon_offset`` (i.e. the
        emissions before offsets are deducted). When ``rate == 0``, directly
        constrains ``carbon_offset[y, z] <= 0`` without summing emissions.
        When ``rate > 0``, scales the constraint to ``ktCO2`` (reusing the
        3-level sparse reduction tree when active).

        Parameters
        ----------
        y : int
            Planned year.
        z : str
            Zone.

        Returns
        -------
        poi.ConstraintIndex
            A constraint of the model.
        """
        model = self.model
        offset_limits = model.params.get('carbon_offset_limit') or {}
        rate = float(offset_limits.get((z, y), 0.0) or 0.0)
        if rate == 0.0:
            return model.add_linear_constraint(
                model.carbon_offset[y, z], poi.Leq, 0
            )
        inv_scale = 1.0 / self._emission_scale
        if (y, z) in self._raw_em_kt:
            raw_kt = self._raw_em_kt[(y, z)]
            lhs = inv_scale * model.carbon_offset[y, z]
            if raw_kt is not None:
                lhs -= rate * raw_kt
            return model.add_linear_constraint(lhs, poi.Leq, 0)
        raw_emissions = poi.quicksum(
            model.carbon_breakdown[y, z, te]
            for te in model.zone_techs.get(z, [])
        )
        lhs = (
            inv_scale * model.carbon_offset[y, z]
            - (rate * inv_scale) * raw_emissions
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def carbon_breakdown(
        self,
        y : int,
        z : str,
        te : str
    ) -> poi.ExprBuilder:
        """Carbon emission cost breakdown.

        Parameters
        ----------
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.

        Returns
        -------
        poi.ExprBuilder
            The expression of the model.
        """
        model = self.model
        ef = model.params['emission_factor'][te, y]
        if ef == 0:
            return poi.ExprBuilder(0)
        w = model.params['weight']
        gen = model.gen
        return (ef / w) * poi.quicksum(
            gen[h, m, y, z, te]
            for m in model.month
            for h in model.hour
        )
