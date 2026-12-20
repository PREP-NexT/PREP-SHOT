#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Public-debt accounting and caps for new-build investment.

Each new-tech investment carries an upfront (undiscounted, non-truncated)
public-debt principal equal to ``public_debt_ratio[te]`` times its
overnight capital outlay ``technology_investment_cost[te, y] *
cap_newtech[y, z, te]``. Unlike ``cost_newtech_breakdown`` in the NPV
objective, public-debt budgets are NOT multiplied by ``inv_factor``:
borrowing limits constrain actual principal disbursed in stage ``y``
without horizon-end salvage truncation, base-year discounting, or
project-WACC interest premiums.

Because ``cap_newtech[y, z, te]`` represents total capacity added over
the modeled stage ``[y, next_modeled_year)`` of length
:math:`\\Delta Y_y` (computed per modeled year to support both uniform
and non-uniform planning-year grids, with :math:`\\Delta Y_{y_{\\max}} = 1`),
annual system-wide and per-zone public-debt limits are scaled by
:math:`\\Delta Y_y`:

.. math::

    {\\rm{public\\_debt}}_{y,z,te}
    = C_{te,y}^{\\rm{tech-inv}}
      \\times {\\rm{cap}}_{y,z,te}^{\\rm{newtech}}
      \\times r^{\\rm{public}}_{te}

    \\sum_{z, te} {\\rm{public\\_debt}}_{y,z,te}
    \\le \\overline{D^{\\rm{sys}}_{y}} \\times \\Delta Y_y
    \\quad\\forall y

    \\sum_{te} {\\rm{public\\_debt}}_{y,z,te}
    \\le \\overline{D^{\\rm{zone}}_{y, z}} \\times \\Delta Y_y
    \\quad\\forall y, z

This module is OFF unless the user provides ``public_debt_ratio``;
the optional caps default to ``+inf`` (no constraint added).
"""

import numpy as np
import pyoptinterface as poi

from prepshot.utils import calc_period_lengths, sparse_tupledict


class AddFinanceConstraints:
    """Public-debt expressions and (optional) cap constraints."""

    def __init__(self, model : object) -> None:
        """Initialize the class and add expressions / constraints.

        Parameters
        ----------
        model : object
            Model object depending on the solver.
        """
        self.model = model
        # Per-year stage duration delta_y = next_modeled_year - y (1 for
        # the final modeled year), handling non-uniform year grids.
        self._period_length = calc_period_lengths(model.year)
        active_yzt = [(y, z, te) for y in model.year
                      for (z, te) in model.active_zt]
        model.public_debt_newtech = sparse_tupledict(
            active_yzt, self.public_debt_newtech_rule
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
        """System-wide upper bound on public debt taken in stage ``y``.

        Annual cap ``public_debt_max_system[y]`` is multiplied by the
        stage duration ``delta_y`` so consecutive, multi-year, and
        non-uniform planning-year grids share the same annual budget
        interpretation. Missing entry or ``+inf`` skips the constraint.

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
        lhs = poi.ExprBuilder(0)
        lhs += poi.quicksum(model.public_debt_newtech.select(y, '*', '*'))
        lhs -= cap * self._period_length[y]
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def public_debt_max_zone_rule(
        self, y : int, z : str,
    ) -> poi.ConstraintIndex:
        """Per-zone upper bound on public debt taken in stage ``y``.

        Annual cap ``public_debt_max_zone[z, y]`` is multiplied by the
        stage duration ``delta_y``. Missing entry or ``+inf`` skips the
        constraint.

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
        lhs = poi.ExprBuilder(0)
        lhs += poi.quicksum(model.public_debt_newtech.select(y, z, '*'))
        lhs -= cap * self._period_length[y]
        return model.add_linear_constraint(lhs, poi.Leq, 0)
