#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Granular operating-reserve constraints (multi-product, LP relaxation).

Generalises the v1.12 / v1.14 reserve module from "one reserve_up +
one reserve_down" to **named reserve products**, each with its own
eligibility and zonal requirement -- matching the structure of real
ancillary-services markets (CAISO, ERCOT, MISO, etc.) and the way
GenX, ReEDS, and PowNet model reserves.

Default product set
===================

Four products ship by default. The direction (up vs down) is encoded
in the product *name* and inferred by the suffix:

* ``regulation_up`` -- frequency regulation, increase output
* ``regulation_down`` -- frequency regulation, decrease output
* ``spinning`` -- contingency reserve, online + ready, up-only
* ``non_spinning`` -- contingency reserve, may be offline, up-only

The full set is read from the ``reserve_eligible`` CSV (column
``product``); any product name that ends in ``_down`` is treated as
a down-direction product, everything else is up.

Constraints
===========

Per ``(h, m, y, z, te)`` and per direction ``d`` -- *headroom is
shared across products in the same direction* (otherwise we would
double-count: a unit's spare megawatts can serve regulation OR
spinning, not both at the same instant):

.. math::

    \\sum_{p \\in \\text{products}_d} \\text{reserve}_{h,m,y,z,t,p}
      + \\text{gen}_{h,m,y,z,t}
    \\le \\text{cap}_{y,z,t} \\cdot p^{\\max}_{t,z,y,m,h} \\cdot \\Delta h
    \\quad (d = \\text{up},\\ t \\notin \\mathcal{STOR})

.. math::

    \\sum_{p \\in \\text{products}_d} \\text{reserve}_{h,m,y,z,t,p}
    \\le \\text{gen}_{h,m,y,z,t}
      - \\text{cap}_{y,z,t} \\cdot p^{\\min}_{t,z,y,m,h} \\cdot \\Delta h
    \\quad (d = \\text{down},\\ t \\notin \\mathcal{STOR})

For symmetric storage technologies (:math:`t \\in \\mathcal{STOR}`),
reserves can be supplied bidirectionally by adjusting both charging and
discharging (reducing charge / increasing discharge for upward reserve,
and reducing discharge / increasing charge for downward reserve), and
must remain energy-feasible within the available state of charge
(:math:`S_{h-1} \\in [0, \\text{cap} \\cdot \\text{EP}]`):

.. math::

    \\sum_{p \\in \\text{products}_{\\text{up}}} \\text{reserve}_{h,m,y,z,t,p}
      + \\text{gen}_{h,m,y,z,t} - \\text{charge}_{h,m,y,z,t}
    \\le \\text{cap}_{y,z,t} \\cdot p^{\\max}_{t,z,y,m,h} \\cdot \\Delta h

.. math::

    \\sum_{p \\in \\text{products}_{\\text{down}}} \\text{reserve}_{h,m,y,z,t,p}
      + \\text{charge}_{h,m,y,z,t} - \\text{gen}_{h,m,y,z,t}
    \\le \\text{cap}_{y,z,t} \\cdot p^{\\max}_{t,z,y,m,h} \\cdot \\Delta h

.. math::

    \\sum_{p \\in \\text{products}_{\\text{up}}} \\text{reserve}_{h,m,y,z,t,p}
      + \\text{gen}_{h,m,y,z,t} - \\text{charge}_{h,m,y,z,t}
    \\le \\eta^{\\text{out}}_{y,t} \\cdot S_{h-1,m,y,z,t}

.. math::

    \\eta^{\\text{in}}_{y,t} \\left(
      \\sum_{p \\in \\text{products}_{\\text{down}}} \\text{reserve}_{h,m,y,z,t,p}
      + \\text{charge}_{h,m,y,z,t} - \\text{gen}_{h,m,y,z,t}
    \\right)
    \\le \\text{cap}_{y,z,t} \\cdot \\text{EP}_t - S_{h-1,m,y,z,t}

Per ``(h, m, y, z, p)`` zonal requirement:

.. math::

    \\sum_{t} \\text{reserve}_{h,m,y,z,t,p}
    \\ge \\text{REQ}_{z,y,p} \\cdot \\Delta h

Non-eligible (tech, product) cells are forced to zero. Products with
no eligible techs in a zone produce a non-binding requirement.

Inputs
======

* ``tech_reserve_eligible.csv`` -- columns ``tech, product, eligible``.
  Missing rows default to ``eligible=0``. v1.12 files (cols ``tech,
  eligible``) are NOT readable by this module; migrate by::

      old:  Coal,1
      new:  Coal,regulation_up,1
            Coal,regulation_down,1
            Coal,spinning,1
            Coal,non_spinning,1

* ``reserve_requirement.csv`` -- columns ``zone, year, product, unit,
  value``. Missing rows default to 0 (non-binding).

Module is gated by ``config.json.reserve_parameters.is_reserve``;
when off, no variables / constraints are built.
"""
import pyoptinterface as poi

from prepshot.utils import sparse_tupledict


def _is_down_product(product: str) -> bool:
    """``True`` for down-direction products (suffix ``_down``).

    Convention chosen so the eligibility CSV stays a single column;
    new products encode their direction in the name (e.g.
    ``flex_ramp_up``, ``flex_ramp_down``).
    """
    return product.endswith('_down')


def _is_offline_product(product: str) -> bool:
    """``True`` for offline upward contingency reserves (e.g. ``non_spinning``).

    Offline products may be supplied by uncommitted capacity up to
    ``cap_existing``; all other upward products (``spinning``,
    ``regulation_up``, etc.) require synchronized online capacity when UC
    is active.
    """
    return product == 'non_spinning' or product.startswith('non_spinning')


class AddReserveConstraints:
    """Granular operating-reserve constraints (multi-product)."""

    def __init__(self, model: object) -> None:
        self.model = model
        if not model.params.get('is_reserve', False):
            return

        # Eligibility: dict[(tech, product) -> 0/1]. The set of
        # *products* is harvested from this dict's keys (any product
        # mentioned for any tech). Keeps the schema lean -- no
        # separate "products" file.
        elig = model.params.get('reserve_eligible') or {}
        if not elig:
            # No eligibility data -> nothing to constrain.
            model.reserve_products = []
            return

        products = sorted({p for (_, p) in elig.keys()})
        model.reserve_products = products
        self.products_up = [p for p in products if not _is_down_product(p)]
        self.products_down = [p for p in products if _is_down_product(p)]

        # Per-(tech, product) eligibility lookup; default False.
        self.is_eligible = {
            (t, p): bool(elig.get((t, p), False))
            for t in model.tech for p in products
        }
        self._eligible_up_by_tech = {
            t: [p for p in self.products_up if self.is_eligible[(t, p)]]
            for t in model.tech
        }
        self._eligible_up_online_by_tech = {
            t: [
                p for p in self.products_up
                if self.is_eligible[(t, p)] and not _is_offline_product(p)
            ]
            for t in model.tech
        }
        self._eligible_down_by_tech = {
            t: [p for p in self.products_down if self.is_eligible[(t, p)]]
            for t in model.tech
        }
        self._eligible_techs_by_zp = {
            (z, p): [
                t for t in model.zone_techs.get(z, [])
                if self.is_eligible[(t, p)]
            ]
            for z in model.zone for p in products
        }

        self._active_zt = set(model.active_zt)
        self._storage_set = set(getattr(model, 'storage_tech', []) or [])
        self._uc_eligible_techs = (
            set(getattr(model, 'uc_eligible_techs', ()) or ())
            if hasattr(model, 'online')
            else set()
        )
        self._uc_unit_size = (
            dict(getattr(model, 'uc_unit_size', {}) or {})
            if self._uc_eligible_techs
            else {}
        )

        # Same p_max_pu / p_min_pu sources as gen_up_bound_rule.
        self._p_max_pu = dict(model.params.get('max_gen_profile') or {})
        self._p_min_pu = dict(model.params.get('min_gen_profile') or {})

        # Sparse 6-D decision variable: reserve[h, m, y, z, t, p] (MWh/step),
        # created only for active (z, t) pairs where (t, p) is eligible.
        # Non-eligible or inactive combinations are omitted structurally
        # instead of creating dense zero-locked variables and equality rows.
        active_ztp = [
            (z, t, p)
            for (z, t) in model.active_zt
            for p in products
            if self.is_eligible[(t, p)]
        ]
        active_hmyztp = [
            (h, m, y, z, t, p)
            for h in model.hour
            for m in model.month
            for y in model.year
            for (z, t, p) in active_ztp
        ]
        _new_var = lambda *_: model.add_variable(lb=0)
        model.reserve = sparse_tupledict(active_hmyztp, _new_var)

        # Kept as an empty tupledict for attribute backwards compatibility;
        # sparse variable creation already prevents non-eligible or inactive
        # cells from contributing to requirements.
        model.reserve_non_eligible_cons = sparse_tupledict(
            [], lambda *_: None
        )

        # Two headroom rules per (h, m, y, z, te) -- one per direction
        # -- summing across eligible products in that direction.
        model.reserve_headroom_up_cons = sparse_tupledict(
            model.active_hmyzte, self.headroom_up_rule
        )
        # When UC is active, online upward reserves (spinning, regulation_up)
        # are additionally bounded by committed online capacity
        # ``online * unit_size * p_max_pu * dt`` while offline reserves
        # (non_spinning) may still draw on uncommitted installed capacity.
        uc_active_hmyzte = [
            key for key in model.active_hmyzte
            if key[4] in self._uc_eligible_techs
            and key[4] not in self._storage_set
        ]
        model.reserve_uc_online_headroom_up_cons = sparse_tupledict(
            uc_active_hmyzte, self.uc_online_headroom_up_rule
        )
        model.reserve_headroom_down_cons = sparse_tupledict(
            model.active_hmyzte, self.headroom_down_rule
        )
        # SOC energy feasibility for storage reserves: upward reserve
        # cannot drain storage below 0; downward reserve cannot overfill
        # storage above cap_existing * epr.
        model.reserve_storage_soc_up_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.storage_soc_up_rule
        )
        model.reserve_storage_soc_down_cons = sparse_tupledict(
            model.active_hmyzte_storage, self.storage_soc_down_rule
        )

        # Per-(h, m, y, z, product) zonal requirement.
        model.reserve_requirement_cons = poi.make_tupledict(
            model.hour, model.month, model.year, model.zone, products,
            rule=self.requirement_rule,
        )

    # ------------------------------------------------------------------
    # Rules

    def headroom_up_rule(self, h, m, y, z, te):
        """Power headroom for upward reserves.

        Generators: ``sum_{p in up} reserve[..., p] + gen <= cap * p_max * dt``.
        Storage (bidirectional): ``sum_{p in up} reserve[..., p] + gen - charge
        <= cap * p_max * dt`` (reducing scheduled charging also frees upward
        net-injection headroom).
        """
        elig_up = self._eligible_up_by_tech.get(te)
        if not elig_up:
            return None
        model = self.model
        p_max_pu = self._p_max_pu.get((te, z, y, m, h), 1)
        dt = model.params['dt']
        lhs = (
            poi.quicksum(
                model.reserve[h, m, y, z, te, p] for p in elig_up
            )
            + model.gen[h, m, y, z, te]
            - model.cap_existing[y, z, te] * p_max_pu * dt
        )
        if te in self._storage_set:
            lhs -= model.charge[h, m, y, z, te]
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def uc_online_headroom_up_rule(self, h, m, y, z, te):
        """Online upward reserve headroom for UC-eligible thermal techs.

        ``sum_{p in up_online} reserve[..., p] + gen
        <= online * unit_size * p_max_pu * dt``.
        Ensures offline units cannot supply spinning or regulation_up
        reserves while still allowing ``non_spinning`` up to installed
        capacity via ``headroom_up_rule``.
        """
        elig_up_online = self._eligible_up_online_by_tech.get(te)
        if not elig_up_online:
            return None
        model = self.model
        u = float(self._uc_unit_size.get(te, 1.0))
        p_max_pu = self._p_max_pu.get((te, z, y, m, h), 1)
        dt = model.params['dt']
        lhs = (
            poi.quicksum(
                model.reserve[h, m, y, z, te, p] for p in elig_up_online
            )
            + model.gen[h, m, y, z, te]
            - model.online[h, m, y, z, te] * u * p_max_pu * dt
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def headroom_down_rule(self, h, m, y, z, te):
        """Power headroom for downward reserves.

        Generators (non-UC): ``sum_{p in down} reserve[..., p]
        <= gen - cap * p_min * dt``.
        Generators (UC-eligible): ``sum_{p in down} reserve[..., p]
        <= gen - online * unit_size * p_min * dt`` so offline units
        (``online = 0, gen = 0``) stay feasible when ``p_min > 0``.
        Storage (bidirectional): ``sum_{p in down} reserve[..., p] + charge
        - gen <= cap * p_max * dt`` (reducing scheduled discharging and/or
        increasing charging up to the inverter limit).
        """
        elig_down = self._eligible_down_by_tech.get(te)
        if not elig_down:
            return None
        model = self.model
        dt = model.params['dt']
        if te in self._storage_set:
            p_max_pu = self._p_max_pu.get((te, z, y, m, h), 1)
            lhs = (
                poi.quicksum(
                    model.reserve[h, m, y, z, te, p]
                    for p in elig_down
                )
                + model.charge[h, m, y, z, te]
                - model.gen[h, m, y, z, te]
                - model.cap_existing[y, z, te] * p_max_pu * dt
            )
            return model.add_linear_constraint(lhs, poi.Leq, 0)
        p_min_pu = self._p_min_pu.get((te, z, y, m, h), 0)
        if te in self._uc_eligible_techs:
            u = float(self._uc_unit_size.get(te, 1.0))
            min_bound = model.online[h, m, y, z, te] * u * p_min_pu * dt
        else:
            min_bound = model.cap_existing[y, z, te] * p_min_pu * dt
        lhs = (
            poi.quicksum(
                model.reserve[h, m, y, z, te, p]
                for p in elig_down
            )
            - model.gen[h, m, y, z, te]
            + min_bound
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def storage_soc_up_rule(self, h, m, y, z, te):
        """SOC energy feasibility for upward storage reserves.

        ``sum_{p in up} reserve[..., p] + gen - charge <= de * storage[h-1]``:
        if upward reserve is deployed over the step, the unit first curtails
        scheduled charging (up to ``charge``) and discharges any remainder
        from ``storage[h-1]`` without dropping below zero.
        """
        elig_up = self._eligible_up_by_tech.get(te)
        if not elig_up:
            return None
        model = self.model
        de = model.params['discharge_efficiency'][te, y]
        lhs = (
            poi.quicksum(
                model.reserve[h, m, y, z, te, p] for p in elig_up
            )
            + model.gen[h, m, y, z, te]
            - model.charge[h, m, y, z, te]
            - de * model.storage[h - 1, m, y, z, te]
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def storage_soc_down_rule(self, h, m, y, z, te):
        """SOC energy feasibility for downward storage reserves.

        ``ce * (sum_{p in down} reserve[..., p] + charge - gen)
        <= cap_existing * epr - storage[h-1]``:
        if downward reserve is deployed over the step, the unit first
        curtails scheduled discharging (up to ``gen``) and charges any
        remainder without exceeding ``cap_existing * epr``.
        """
        elig_down = self._eligible_down_by_tech.get(te)
        if not elig_down:
            return None
        model = self.model
        ce = model.params['charge_efficiency'][te, y]
        epr = model.params['energy_to_power_ratio'][te]
        lhs = (
            ce * (
                poi.quicksum(
                    model.reserve[h, m, y, z, te, p]
                    for p in elig_down
                )
                + model.charge[h, m, y, z, te]
                - model.gen[h, m, y, z, te]
            )
            + model.storage[h - 1, m, y, z, te]
            - model.cap_existing[y, z, te] * epr
        )
        return model.add_linear_constraint(lhs, poi.Leq, 0)

    def requirement_rule(self, h, m, y, z, p):
        """``sum_t reserve[..., t, p] >= REQ[z, y, p] * dt``.

        Requirement file ``reserve_requirement.csv`` cols
        ``zone, year, product, unit, value``. Missing rows -> 0 (the
        constraint becomes ``0 >= 0`` and is skipped here for solver
        cleanliness).
        """
        model = self.model
        req_lookup = model.params.get('reserve_requirement') or {}
        req_mw = req_lookup.get((z, y, p), 0)
        if req_mw == 0:
            return None
        dt = model.params['dt']
        eligible_techs = self._eligible_techs_by_zp[(z, p)]
        if not eligible_techs:
            lhs = poi.ExprBuilder(-req_mw * dt)
        else:
            lhs = poi.quicksum(
                model.reserve[h, m, y, z, t, p] for t in eligible_techs
            ) - req_mw * dt
        return model.add_linear_constraint(lhs, poi.Geq, 0)
