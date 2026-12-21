#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""This module contains energy storage related functions. Symmetrical energy 
storage system is considered in this module. It means that the energy storage
system has the same power capacity for charging and discharging.

For a symmetric energy storage system sharing a single power-conversion
interface, the combined grid-side charging
(:math:`{\\rm{charge}}_{h,m,y,z,e}`) and discharging
(:math:`{\\rm{gen}}_{h,m,y,z,e}`) energy in each time step cannot exceed
the available installed power capacity:

.. math::

    {\\rm{charge}}_{h,m,y,z,e}+{\\rm{gen}}_{h,m,y,z,e}\\le
    {\\rm{cap}}_{y,z,e}^{\\rm{existingtech}}\\times
    p^{\\max}_{e,z,y,m,h}\\times\\Delta h
    \\quad\\forall h,m,y,z,e\\in {\\mathcal{STOR}}

Changes in stored electricity
(:math:`{\\rm{storage}}_{h,m,y,z,e}^{\\rm{energy}}`) in two successive periods
should be balanced by the charging (:math:`{\\rm{charge}}_{h,m,y,z,e}`) and
discharging (:math:`{\\rm{gen}}_{h,m,y,z,e}`) processes. Both are measured on
the grid side, so the charging efficiency (:math:`\\eta_{y,e}^{\\rm{in}}`) and
discharging efficiency (:math:`\\eta_{y,e}^{\\rm{out}}`) enter the balance:

.. math::
    
    {\\rm{storage}}_{h,m,y,z,e}^{\\rm{energy}}-
    {\\rm{storage}}_{h-1,m,y,z,e}^{\\rm{energy}}
    ={\\rm{charge}}_{h,m,y,z,e}\\times\\eta_{y,e}^{\\rm{in}}
    -{\\rm{gen}}_{h,m,y,z,e}/\\eta_{y,e}^{\\rm{out}}

The energy discharged in a time step cannot exceed the energy stored at the
end of the previous one:

.. math::

    {\\rm{gen}}_{h,m,y,z,e}/\\eta_{y,e}^{\\rm{out}}\\le
    {\\rm{storage}}_{h-1,m,y,z,e}^{\\rm{energy}}
    \\quad\\forall h,m,y,z,e\\in {\\mathcal{STOR}}

In addition, the initial (when :math:`h=h_{\rm{start}}`) stored electricity
(:math:`{\\rm{storage}}_{h=h_{\\rm{start}},m,y,z,e}^{\\rm{energy}}`) of
storage technology :math:`e` in each month of each year can be calculated
based on the proportion of the maximum storage capacity, as follows:

.. math::

    {\\rm{storage}}_{h=h_{\\rm{start}},m,y,z,e}^{\\rm{energy}}
    ={{\\rm{STORAGE}}}_{m,y,z,e}^{\\rm{energy}}\\times{{\\rm{EP}}}_e\\times
    {\\rm{cap}}_{y,z,e}^{\\rm{existingtech}}\\quad\\forall m,y,z,e\\in
    {\\mathcal{STOR}}

The instantaneous storage energy level
(:math:`{\\rm{storage}}_{h,m,y,z,e}^{\\rm{energy}}`) of storage technology
:math:`e` should not exceed the maximum energy storage capacity, as follows:

.. math::

    {\\rm{storage}}_{h,m,y,z,e}^{\\rm{energy}}\\le{{\\rm{EP}}}_e\\times
    {\\rm{cap}}_{y,z,e}^{\\rm{existingtech}}
    \\quad\\forall h,m,y,z,e\\in {\\mathcal{STOR}}
"""

from collections import defaultdict
from typing import Union

import pyoptinterface as poi

from prepshot.utils import sparse_tupledict

class AddStorageConstraints:
    """Energy storage class.
    """
    def __init__(self, model : object) -> None:
        """Initialize the class and add constraints.
        
        Parameters
        ----------
        model : object
            Model object depending on the solver.
        """
        self.model = model
        self._p_max_pu = dict(model.params.get('max_gen_profile') or {})
        # Iterate sparsely over (z, te) pairs in ``model.active_zt_storage``.
        # Matches the sparse creation of ``model.storage`` / ``model.gen`` /
        # ``model.charge`` in model.py: a storage tech that is not
        # deployed (nor buildable) in a zone has no variables there, so
        # a dense zone x storage_tech product would KeyError.
        active_myzte_storage = [
            (m, y, z, te)
            for m in model.month
            for y in model.year
            for (z, te) in model.active_zt_storage
        ]
        # Soft terminal storage shortfall (PCM rolling windows, Issue #55):
        # active only when the hard cyclical end-storage equality is
        # skipped and ``terminal_storage_penalty > 0``.
        penalty = float(model.params.get('terminal_storage_penalty') or 0.0)
        if penalty < 0:
            raise ValueError(
                "terminal_storage_penalty must be non-negative, "
                f"got {penalty}"
            )
        self._soft_terminal_penalty = (
            penalty if model.params.get('skip_end_storage', False) else 0.0
        )
        self._terminal_targets = self._resolve_terminal_targets()
        if self._soft_terminal_penalty > 0 and active_myzte_storage:
            soft_keys = [
                (m, y, z, te) for (m, y, z, te) in active_myzte_storage
                if (self._get_terminal_target(te, z) or 0.0) > 0.0
            ]
            if soft_keys:
                model.storage_shortfall = sparse_tupledict(
                    soft_keys,
                    lambda *_: model.add_variable(lb=0),
                )
        model.energy_storage_balance_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.energy_storage_balance_rule
        )
        model.init_energy_storage_cons = sparse_tupledict(
            active_myzte_storage, self.init_energy_storage_rule
        )
        model.end_energy_storage_cons = sparse_tupledict(
            active_myzte_storage, self.end_energy_storage_rule
        )
        model.energy_storage_up_bound_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.energy_storage_up_bound_rule
        )
        model.energy_storage_gen_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.energy_storage_gen_rule
        )
        model.charge_up_bound_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.charge_up_bound_rule
        )

    def energy_storage_balance_rule(
        self, h : int, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """Energy storage balance.

        Parameters
        ----------
        h : int
            Hour.
        m : int
            Month.
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.
            
        Returns
        -------
        poi.ConstraintIndex
            The constraint of the model.
        """
        model = self.model
        de = model.params['discharge_efficiency'][te, y]
        ce = model.params['charge_efficiency'][te, y]
        return model.add_linear_constraint(
            model.storage[h, m, y, z, te] - (
                model.storage[h-1, m, y, z, te]
                - model.gen[h, m, y, z, te] / de
                + model.charge[h, m, y, z, te] * ce
            ),
            poi.Eq,
            0
        )

    def init_energy_storage_rule(
        self, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """Initial energy storage.

        Parameters
        ----------
        m : int
            Month.
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.
            
        Returns
        -------
        poi.ConstraintIndex
            The constraint of the model.
        """
        model = self.model
        esl = model.params['initial_energy_storage_level'][te, z]
        # Energy-to-power ratio is in hours (MWh per MW), so the energy
        # capacity cap * epr does not depend on the time step length.
        epr = model.params['energy_to_power_ratio'][te]
        # storage[hour_p[0], ...] is the prior-hour anchor: hour 0 in
        # CEM mode (where model.hour starts at 1), or h_first - 1 in a
        # PCM rolling-horizon window.
        lhs = (
            model.storage[model.hour_p[0], m, y, z, te]
            - esl * model.cap_existing[y, z, te] * epr
        )
        return model.add_linear_constraint(lhs, poi.Eq, 0)

    def _resolve_terminal_targets(self) -> dict:
        """Return the ``(tech, zone) -> fraction`` target map for soft
        terminal storage constraints.

        Uses ``params['terminal_storage_target']`` when provided (set by
        PCM to the dataset's original ``initial_energy_storage_level``
        before carried-over window SOC overwrites it), falling back to
        ``params['initial_energy_storage_level']``.
        """
        params = self.model.params
        if params.get('terminal_storage_target') is not None:
            return params['terminal_storage_target']
        return params.get('initial_energy_storage_level') or {}

    def _get_terminal_target(self, te : str, z : str):
        """Look up the target SOC fraction for ``(te, z)``."""
        targets = self._terminal_targets
        if isinstance(targets, defaultdict):
            return targets[te, z]
        return targets.get((te, z))

    def end_energy_storage_rule(
        self, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """End energy storage.

        In CEM mode (``skip_end_storage`` false), enforces a cyclical
        equality returning storage at the final hour to the prior-hour
        anchor ``hour_p[0]``.

        In PCM mode (``skip_end_storage`` true):

        * when ``terminal_storage_penalty > 0``, adds a soft target
          ``storage[h_end] + storage_shortfall >= target * cap * epr``
          whose shortfall is priced in ``cost.py`` (never infeasible,
          prevents end-of-window drawdown);
        * when ``terminal_storage_penalty == 0``, leaves terminal SOC
          unconstrained.

        Parameters
        ----------
        m : int
            Month.
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.
            
        Returns
        -------
        poi.ConstraintIndex
            The constraint of the model, or ``None`` when unconstrained.
        """
        model = self.model
        h_end = model.hour[-1]
        if model.params.get('skip_end_storage', False):
            if self._soft_terminal_penalty <= 0:
                return None
            target_esl = self._get_terminal_target(te, z)
            if target_esl is None or target_esl <= 0:
                return None
            epr = model.params['energy_to_power_ratio'][te]
            lhs = (
                model.storage[h_end, m, y, z, te]
                + model.storage_shortfall[m, y, z, te]
                - target_esl * model.cap_existing[y, z, te] * epr
            )
            return model.add_linear_constraint(lhs, poi.Geq, 0)
        lhs = (
            model.storage[h_end, m, y, z, te]
            - model.storage[model.hour_p[0], m, y, z, te]
        )
        return model.add_linear_constraint(lhs, poi.Eq, 0)

    def energy_storage_up_bound_rule(
        self, h : int, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """Energy storage upper bound.

        Parameters
        ----------
        h : int
            Hour.
        m : int
            Month.
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.

        Returns
        -------
        poi.ConstraintIndex
            The constraint of the model.
        """
        model = self.model
        epr = model.params['energy_to_power_ratio'][te]
        lhs = (
            model.storage[h, m, y, z, te]
            - model.cap_existing[y, z, te] * epr
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def charge_up_bound_rule(
        self, h : int, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """``charge[h] + gen[h] <= cap_existing * p_max_pu * dt``.

        For symmetric storage sharing one bidirectional inverter /
        power-conversion unit, total grid-side throughput (charging plus
        discharging) in a single timestep cannot exceed the available
        installed power capacity. Tightens the previous charge-only
        bound and applies the same time-varying ``p_max_pu``
        availability profile as ``gen_up_bound_rule``.
        """
        model = self.model
        p_max_pu = self._p_max_pu.get((te, z, y, m, h), 1)
        lhs = (
            model.charge[h, m, y, z, te]
            + model.gen[h, m, y, z, te]
            - model.cap_existing[y, z, te] * p_max_pu * model.params['dt']
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def energy_storage_gen_rule(
        self, h : int, m : int, y : int, z : str, te : str
    ) -> poi.ConstraintIndex:
        """Energy storage generation.

        Parameters
        ----------
        h : int
            Hour.
        m : int
            Month.
        y : int
            Year.
        z : str
            Zone.
        te : str
            Technology.
            
        Returns
        -------
        poi.ConstraintIndex
            The constraint of the model.
        """
        model = self.model
        de = model.params['discharge_efficiency'][te, y]
        lhs = model.gen[h, m, y, z, te] / de                                  \
            - model.storage[h-1, m, y, z, te]
        return model.add_linear_constraint(lhs, poi.Leq, 0)
