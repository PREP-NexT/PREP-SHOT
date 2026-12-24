#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Public-debt accounting and caps for new-build investment.

Each new-tech investment carries an upfront (undiscounted, non-truncated)
public-debt principal equal to ``public_debt_ratio[te]`` times its
overnight capital outlay ``technology_investment_cost[te, y] *
cap_newtech[y, z, te]``. Unlike ``cost_newtech_breakdown`` in the NPV
objective, public-debt budgets are NOT multiplied by ``inv_factor``:
borrowing limits constrain actual principal disbursed for modeled year
``y`` (in the same constant real-dollar currency basis as
``tech_investment_cost.csv``), without horizon-end salvage truncation,
time-value-of-money discounting, or project-WACC interest premiums.

Consistent with ``tech_candidates.csv`` (where users supply total
buildable capacity for each modeled year/stage), the system-wide and
per-zone public-debt caps represent the **total** upfront public-debt
budget for modeled year ``y`` (in ``dollar``, with no automatic stage-
length scaling):

.. math::

    {\\rm{public\\_debt}}_{y,z,te}
    = C_{te,y}^{\\rm{tech-inv}}
      \\times {\\rm{cap}}_{y,z,te}^{\\rm{newtech}}
      \\times r^{\\rm{public}}_{te}

    \\sum_{z, te} {\\rm{public\\_debt}}_{y,z,te}
    \\le \\overline{D^{\\rm{sys}}_{y}}
    \\quad\\forall y

    \\sum_{te} {\\rm{public\\_debt}}_{y,z,te}
    \\le \\overline{D^{\\rm{zone}}_{y, z}}
    \\quad\\forall y, z

This module is OFF unless the user provides ``public_debt_ratio``;
the optional caps default to ``+inf`` (no constraint added).

Note on internal numerical scaling:
``model.public_debt_newtech`` remains in physical USD so ``output_data.py``
and downstream readers require no conversion. For numerical conditioning,
``public_debt_max_system_cons`` and ``public_debt_max_zone_cons`` divide both
sides of each cap constraint by ``model._finance_scale = 1e6`` (modeling the
row in million USD, ``MUSD``). Constraint duals are therefore in
``USD/MUSD`` (divide by ``model._finance_scale`` for dimensionless
``USD/USD``).
"""

import numpy as np
import pyoptinterface as poi

from prepshot.utils import sparse_tupledict


class AddFinanceConstraints:
    """Public-debt expressions and (optional) cap constraints."""
    _FINANCE_SCALE = 1e6

    def __init__(self, model : object) -> None:
        """Initialize the class and add expressions / constraints.

        Parameters
        ----------
        model : object
            Model object depending on the solver.
        """
        self.model = model
        self._finance_scale = self._FINANCE_SCALE
        model._finance_scale = self._finance_scale
        model.public_debt_newtech = sparse_tupledict(
            model.active_yzt, self.public_debt_newtech_rule
        )
        model.public_debt_max_system_cons = poi.make_tupledict(
            model.year,
            rule=self.public_debt_max_system_rule,
        )
        model.public_debt_max_zone_cons = poi.make_tupledict(
            model.year, model.zone,
            rule=self.public_debt_max_zone_rule,
        )

    def public_debt_newtech_rule(
        self, y : int, z : str, te : str,
    ) -> poi.ExprBuilder:
        """Upfront public-debt principal incurred by a new-tech investment.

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
            Undiscounted upfront public-debt principal for ``(y, z, te)``.
        """
        model = self.model
        tic = model.params['technology_investment_cost'][te, y]
        ratio = model.params['public_debt_ratio'][te]
        return tic * model.cap_newtech[y, z, te] * ratio

    def public_debt_max_system_rule(
        self, y : int,
    ) -> poi.ConstraintIndex:
        """System-wide upper bound on upfront public debt in modeled year ``y``.

        ``public_debt_max_system[y]`` is the total upfront public-debt
        budget (in constant real dollars, undiscounted) for modeled year
        ``y``. Missing entry or ``+inf`` skips the constraint.

        Parameters
        ----------
        y : int
            Year.

        Returns
        -------
        poi.ConstraintIndex or None
            The cap constraint, or ``None`` if uncapped.
        """
        model = self.model
        caps = model.params.get('public_debt_max_system') or {}
        cap = caps.get(y)
        if cap is None or cap == np.inf:
            return None
        inv_scale = 1.0 / self._finance_scale
        lhs = poi.ExprBuilder(0)
        lhs += (
            poi.quicksum(
                model.public_debt_newtech[y, z, te]
                for (z, te) in model.active_zt
            )
            * inv_scale
        )
        lhs -= cap * inv_scale
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def public_debt_max_zone_rule(
        self, y : int, z : str,
    ) -> poi.ConstraintIndex:
        """Per-zone upper bound on upfront public debt in modeled year ``y``.

        ``public_debt_max_zone[z, y]`` is the total upfront public-debt
        budget (in constant real dollars, undiscounted) for zone ``z`` in
        modeled year ``y``. Both sides are scaled internally by
        ``1 / model._finance_scale`` (``MUSD``); duals are in ``USD/MUSD``.
        Missing entry or ``+inf`` skips the constraint.

        Parameters
        ----------
        y : int
            Year.
        z : str
            Zone.

        Returns
        -------
        poi.ConstraintIndex or None
            The cap constraint, or ``None`` if uncapped.
        """
        model = self.model
        caps = model.params.get('public_debt_max_zone') or {}
        cap = caps.get((z, y))
        if cap is None or cap == np.inf:
            return None
        inv_scale = 1.0 / self._finance_scale
        lhs = poi.ExprBuilder(0)
        lhs += (
            poi.quicksum(
                model.public_debt_newtech[y, z, te]
                for te in model.zone_techs.get(z, [])
            )
            * inv_scale
        )
        lhs -= cap * inv_scale
        return model.add_linear_constraint(lhs, poi.Leq, 0)
