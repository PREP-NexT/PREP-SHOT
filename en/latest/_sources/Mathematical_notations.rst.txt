Mathematical Notation
=========================

This page provides a detailed description of the mathematical notations used for formulating the model's objective function and constraints :cite:p:`liu2023`.

Unit List
---------

The description of the units used in this page are as follows:

.. list-table::
   :widths: 10 50
   :header-rows: 1
   :align: left

   * - Unit
     - Description

   * - hr
     - Hour

   * - yr
     - Year

   * - dollar
     - US Dollar

   * - kW
     - Kilowatt

   * - MW
     - Megawatt

   * - MWh
     - Megawatt-hour

   * - MWy
     - Megawatt-year

   * - MW-km
     - Megawatt-kilometer

   * - tonne
     - Tonne
   
   * - m
     - Meter

   * - s
     - Second

   * - N/A
     - Not Applicable

Set List
--------

.. list-table::
   :widths: 30 60 10
   :header-rows: 1
   :align: left

   * - Set
     - Description
     - Unit

   * - :math:`e \in \mathcal{E}`
     - Technology
     - N/A

   * - :math:`h, h_{\rm{start}}, h_{\rm{end}} \in \mathcal{H}`
     - Hour
     - hr

   * - :math:`y, y_{\rm{next}}, y_{\rm{pre}}, y_{\rm{start}}, y_{\rm{end}} \in \rm \mathcal{Y}`
     - Year
     - yr

   * - :math:`m \in \rm \mathcal{M}`
     - Month
     - N/A

   * - :math:`z, z_{\rm{from}}, z_{\rm{to}} \in \mathcal{Z}`
     - Zone
     - N/A

   * - :math:`{\rm{age}} \in \mathcal{AGE}`
     - Operation time
     - yr

   * - :math:`s, {\rm{su}} \in \mathcal{S}`
     - Hydropower station
     - N/A

   * - :math:`\mathcal{IU}_{\it{s}} \in \mathcal{S}`
     - Immediate upstream hydropower stations of hydropower station :math:`s`
     - N/A

   * - :math:`\mathcal{SZ}_{\it{z}} \in \mathcal{S}`
     - Subset of hydropower stations located in zone :math:`z`
     - N/A

   * - :math:`\mathcal{DISP} \in \mathcal{E}`
     - Subset of dispatchable technology
     - N/A

   * - :math:`\mathcal{NDISP} \in \mathcal{E}`
     - Subset of non-dispatchable technology
     - N/A

   * - :math:`\mathcal{STOR} \in \mathcal{E}`
     - Subset of storage technology
     - N/A

Variable List
-------------

.. list-table::
   :widths: 20 70 10
   :header-rows: 1
   :align: left
  
   * - Symbol
     - Description
     - Unit

   * - :math:`\rm{cost}^{\rm{total}}`
     - System-wide total cost.
     - dollar

   * - :math:`\rm{cost}^{\rm{var}}_{\rm{tech}}`
     - System-wide variable Operation and Maintenance (O&M) cost of technologies.
     - dollar

   * - :math:`\rm{cost}^{\rm{fuel}}`
     - System-wide fuel cost of technologies.
     - dollar

   * - :math:`\rm{cost}^{\rm{fix}}_{\rm{tech}}`
     - System-wide fixed O&M cost of technologies.
     - dollar

   * - :math:`\rm{cost}^{\rm{fix}}_{\rm{line}}` 
     - System-wide fixed O&M cost of transmission lines.
     - dollar

   * - :math:`\rm{cost}^{\rm{inv}}_{\rm{tech}}`
     - System-wide capital cost of technologies.
     - dollar

   * - :math:`\rm{cost}^{\rm{inv}}_{\rm{line}}`
     - System-wide capital cost of transmission lines.
     - dollar

   * - :math:`\rm{cost}^{\rm{annualfuel}}_{\it{y}}`
     - Fuel cost of technologies in the modelled year :math:`y` (the present value of modelled year :math:`y`).
     - dollar

   * - :math:`\rm{cost}^{\rm{fuel}}_{\it{y}}`
     - Fuel cost of technologies accumulated from modelled year :math:`y` to a non-modelled year before the immediate next modelled year (the present value of modelled year :math:`y`).
     - dollar

   * - :math:`\rm{gen}_{\it{h,m,y,z,e}}`
     - Power generation of technology :math:`e` in zone :math:`z` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MWh

   * - :math:`\rm{charge}_{\it{h,m,y,z,e}}`
     - Charging electricity of storage technology :math:`e` in zone :math:`z` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MWh

   * - :math:`\rm{export}_{{\it{h,m,y,z}}_{\rm{from}},{\it{z}}_{\rm{to}}}`
     - Electric energy exported from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MWh

   * - :math:`\rm{import}_{{\it{h,m,y,z}}_{\rm{from}},{\it{z}}_{\rm{to}}}`
     - Electric energy imported from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}`  in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MWh

   * - :math:`\rm{storage}_{\it{h,m,y,z,e}}^{\rm{energy}}`
     - Energy storage level of storage technology :math:`e` in hour :math:`h` in month :math:`m` of year :math:`y` in zone :math:`z`.
     - MWh

   * - :math:`\rm{storage}_{\it{s,h,m,y}}^{\rm{reservoir}}` 
     - Reservoir storage corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - :math:`\text{m}^\text{3}`

   * - :math:`\rm{power}_{\it{h,m,y,z,e}}` 
     - Overall power output of technology :math:`e` in zone :math:`z` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MW

   * - :math:`\rm{power}_{\it{h,m,y,z,e}}^{\it{c}}` 
     - Charging power of storage technology :math:`e` in zone :math:`z` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MW

   * - :math:`\rm{power}_{\it{h,m,y,z,e}}^{\rm{up}}`
     - Increment in power output of technology :math:`e` in zone :math:`z` from hour :math:`h`-1 to hour :math:`h` in month :math:`m` of year :math:`y`.
     - MW

   * - :math:`\rm{power}_{\it{h,m,y,z,e}}^{\rm{down}}`
     - Decrement in power output of technology :math:`e` in zone :math:`z` from hour :math:`h`-1 to hour :math:`h` in month :math:`m` of year :math:`y`.
     - MW

   * - :math:`\rm{power}_{\it{s,h,m,y}}^{\rm{hydro}}`
     - Power output of hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - MW

   * - :math:`\rm{cap}_{\it{y,z,e}}^{\rm{existingtech}}`
     - Existing installed capacity of technology :math:`e` in year :math:`y` in zone :math:`z`.
     - MW

   * - :math:`\rm{cap}_{{\it{y,z}}_{\rm{from}},{\it{z}}_{\rm{to}}}^{\rm{existingline}}` 
     - Existing transmission capacity in year :math:`y` from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}`.
     - MW

   * - :math:`\rm{cap}_{\it{y,z,e}}^{invtech}`
     - Installed capacity of newly built technology :math:`e` in year :math:`y` in zone :math:`z`.
     - MW
   * - :math:`\rm{cap}_{{\it{y,z}}_{\rm{from}},{\it{z}}_{\rm{to}}}^{\rm{invline}}` 
     - Capacity of newly built transmission lines from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}` in year :math:`y`
     - MW
  
   * - :math:`\rm{cap}_{\it{y,z,e}}^{\rm{remaining}}`
     - Remaining installed capacity of technology :math:`e` in year :math:`y` in zone :math:`z`
     - MW

   * - :math:`\rm{carbon}_{\it{y,e}}^{\rm{tech}}`
     - Carbon dioxide equivalent emissions of technology :math:`e` in year :math:`y`
     - tonne
   
   * - :math:`\rm{carbon}_{\it y}`
     - Carbon dioxide equivalent emissions of the entire energy system in year :math:`y`
     - tonne

   * - :math:`\rm{inflow}_{\it{s,h,m,y}}^{\rm{total}}`
     - Total inflow of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - :math:`\text{m}^\text{3}/\text{s}` 
 
   * - :math:`\rm{outflow}_{\it{s,h,m,y}}^{\rm{total}}`
     - Total outflow of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - :math:`\text{m}^\text{3}/\text{s}`   

   * - :math:`\rm{outflow}_{\it{s,h,m,y}}^{\rm{gen}}`
     - Generation outflow of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - :math:`\text{m}^\text{3}/\text{s}` 

   * - :math:`\rm{outflow}_{\it{s,h,m,y}}^{\rm{withdraw}}`
     - Water withdrawal of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - :math:`\text{m}^\text{3}/\text{s}`

   * - :math:`\rm{outflow}_{\it{s,h,m,y}}^{\rm{spillage}}`
     - Spillage outflow of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - :math:`\text{m}^\text{3}/\text{s}`

   * - :math:`\rm{head}_{\it{s,h,m,y}}^{\rm{net}}`
     - Net water head of hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - m 

   * - :math:`\rm{head}_{\it{s,h,m,y}}^{\rm{loss}}`
     - Water head loss of hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y` 
     - m 

   * - :math:`z_{\it{s,h,m,y}}^{\rm{forebay}}`
     - Forebay water level of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - m 

   * - :math:`z_{\it{s,h,m,y}}^{\rm{tailrace}}`
     - Tailrace water level of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`
     - m 

Parameter List
--------------

.. list-table::
   :widths: 25 60 15
   :header-rows: 1
   :align: left
   
   * - Symbol
     - Description
     - Unit

   * - :math:`{{C}}_{\it{y,z,e}}^{{\rm{vartech}}}`
     - Variable O&M cost per unit power generation from technology :math:`e` in year :math:`y` in zone :math:`z`.
     - dollar/MWh

   * - :math:`{{C}}_{\it{y,z,e}}^{\rm{fuel}}`
     - Fuel cost per unit power generation from technology :math:`e` in year :math:`y` in zone :math:`z`.
     - dollar/MWh

   * - :math:`{{C}}_{\it{y,z,e}}^{\rm{fixtech}}`
     - Fixed O&M cost per year per unit existing capacity of technology :math:`e` in year :math:`y` in zone :math:`z`.
     - dollar/MW-yr

   * - :math:`{{C}}_{\it{y,z,e}}^{\rm{invtech}}`
     - Capital cost per unit installed capacity of technology :math:`e` in year :math:`y` in zone :math:`z`.
     - dollar/MW

   * - :math:`{{C}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{varline}}`
     - Variable O&M cost per unit transmitted electricity from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}` in year :math:`y`.
     - dollar/MWh

   * - :math:`{{C}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{fixline}}`
     - Fixed O&M cost per year per unit existing capacity per unit length of transmission line from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}` in year :math:`y`.
     - dollar/MW-km-yr

   * - :math:`{{C}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{invline}}`
     - Capital cost per unit capacity per unit length of transmission line from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}` in year :math:`y`.
     - dollar/MW-km

   * - :math:`{\rm{CARBON}}_{\it{y,z,e}}`
     - Carbon dioxide equivalent emission per unit power generation from technology :math:`e` in year :math:`y` in zone :math:`z`.
     - tonne/MWh

   * - :math:`\overline{{\rm{CARBON}}}_{y}`
     - Upper bound of carbon dioxide equivalent emission summed across all zones and technologies in year :math:`y`.
     - tonne

   * - :math:`{{\rm{DEMAND}}}_{h,m,y,z}`
     - Average power demand in hour :math:`h` in month :math:`m` of year :math:`y` in zone :math:`z`.
     - MW

   * - :math:`{{\rm{CAP}}}_{{\it{cy}},{\it{z,e}}}^{{\rm{inittech}}}`
     - Existing installed capacity of technology :math:`e` commissioned in year :math:`cy` in zone :math:`z`.
     - MW

   * - :math:`{{\rm{CAP}}}_{{\it{cy}},{\it{z}}_{\rm{from}},{\it{z}}_{\rm{to}}}^{\rm{initline}}`
     - Existing installed capacity of transmission lines commissioned in year :math:`cy` from zone :math:`z_{\rm{from}}` to zone :math:`{\it{z}}_{\rm{to}}`.
     - MW

   * - :math:`{{\rm{CAP}}}_s^{\rm{hydro}}`
     - Nameplate capacity of hydropower station :math:`s`.
     - MW

   * - :math:`{\underline{{\rm{POWER}}}}_s^{\rm{hydro}}`
     - Guaranteed minimum power output of hydropower station :math:`s`.
     - MW

   * - :math:`{\underline{{\rm{POWER}}}}_{\it{h,m,y,z,e}}^{\it{c}}`
     - Minimum charge power of storage technology :math:`e` in hour :math:`h` in month :math:`m` of year :math:`y` in zone :math:`z`, expressed as a percentage of the existing capacity of storage technology :math:`e`.
     - N/A

   * - :math:`{{\rm{STORAGE}}}_{\it{m,y,z,e}}^{\rm{energy}}`
     - Energy storage level of technology :math:`e` at the beginning of month :math:`m` of year :math:`y` in zone :math:`z`, expressed as a percentage of the maximum energy storage capacity of storage technology :math:`e`.
     - N/A

   * - :math:`{R}_e^{\rm{up}}`
     - Allowed maximum ramping up capacity of technology :math:`e` in two successive periods, expressed as a fraction of the existing capacity of technology :math:`e`.
     - 1/hr

   * - :math:`{R}_e^{\rm{down}}`
     - Allowed maximum ramping down capacity of technology :math:`e` in two successive periods, expressed as a fraction of the existing capacity of technology :math:`e`.
     - 1/hr

   * - :math:`{{\rm{STORAGE}}}_{s,m,y}^{\rm{initreservoir}}`
     - Initial reservoir storage corresponding to hydropower station :math:`s` in month :math:`m` of year :math:`y`.
     - :math:`{\rm m}^{\rm 3}`

   * - :math:`{{\rm{STORAGE}}}_{s,m,y}^{\rm{endreservoir}}`
     - Terminal reservoir storage corresponding to hydropower station :math:`s` in month :math:`m` of year :math:`y`.
     - :math:`{\rm m}^{\rm 3}`

   * - :math:`{\overline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}`
     - Upper bound of reservoir storage corresponding to hydropower station :math:`s`.
     - :math:`{\rm m}^{\rm 3}`

   * - :math:`{\underline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}`
     - Lower bound of reservoir storage corresponding to hydropower station :math:`s`.
     - :math:`{\rm m}^{\rm 3}`

   * - :math:`{{\rm{INFLOW}}}_{\it{s,h,m,y}}^{\rm{net}}`
     - Net inflow of reservoir corresponding to hydropower station :math:`s` in hour :math:`h` in month :math:`m` of year :math:`y`.
     - :math:`{\rm m}^{\rm 3}/{\rm s}`

   * - :math:`{\rm{OUTFLOW}}_s^{\rm{gen}}`
     - Maximum outflow that can be released through turbines of hydropower station :math:`s`.
     - :math:`{\rm m}^{\rm 3}/{\rm s}`

   * - :math:`{\rm{OUTFLOW}}_s^{\rm{spillage}}`
     - Maximum outflow that can be released through spillway of reservoir corresponding to hydropower station :math:`s`.
     - :math:`{\rm m}^{\rm 3}/{\rm s}`

   * - :math:`{\rm{OUTFLOW}}_s`
     - Minimum outflow of reservoir corresponding to hydropower station :math:`s` to meet water supply, environmental flow requirements, flood management, and others.
     - :math:`{\rm m}^{\rm 3}/{\rm s}`

   * - :math:`\omega`
     - Weight factor to extrapolate representative operation day(s) to a full year (8760 hours).
     - N/A

   * - :math:`\rho`
     - Density of water.
     - :math:`\rm{kg}/\rm{m}^\text{3}`

   * - :math:`g`
     - Acceleration of gravity.
     - :math:`\rm{m}/\rm{s}^\text{2}`

   * - :math:`\eta_{y,e}^{\rm{in}}`
     - Charging efficiency of storage technology :math:`e` in year :math:`y`.
     - N/A

   * - :math:`\eta_{y,e}^{\rm{out}}`
     - Generation efficiency of technology :math:`e` in year :math:`y`.
     - N/A

   * - :math:`\eta_s`
     - Generation efficiency of converting water energy to electric energy in hydropower station :math:`s`.
     - N/A

   * - :math:`\eta_{z_{\rm{from}},z_{\rm{to}}}^{\rm{trans}}`
     - Transmission efficiency of transmission lines from zone :math:`z_{\rm{from}}` to zone :math:`z_{\rm{to}}`.
     - N/A

   * - :math:`\tau_{{\rm{su}},s}`
     - Water travel (or propagation) time from the upstream hydropower station :math:`{\rm{su}}` to the immediate downstream hydropower station :math:`s`.
     - hr

   * - :math:`\Delta h`
     - Time step.
     - hr

   * - :math:`r`
     - Discount rate.
     - N/A

   * - :math:`{T}_e`
     - Lifetime of technology :math:`e`.
     - yr

   * - :math:`{T}_{\rm{line}}`
     - Lifetime of transmission line.
     - yr

   * - :math:`{\rm{EP}}_e`
     - Energy-to-power ratio of storage technology :math:`e` (MWh of storage capacity per MW of power capacity).
     - hr

Objective Functions
-------------------

Costs
+++++

The objective function of the model is to minimize the net present value of the system's cost. This includes capital cost, fixed O&M cost, variable cost and fuel cost by cost type, technology cost, transmission line cost by the source of cost, and operation cost and planning cost by the source of cost.

The cost equations are defined as follows:

.. image:: ./_static/cost_eq.png
  :width: 700
  :align: center
  :alt: Calculation of system-wide total cost

.. math::
  
  \rm{cost}_{\rm{tech}}^{\rm{var}} &= \frac{\sum_{h,m,y,z,\rm{e}}C_{y,z,\rm{e}}^{\rm{tech-var}}\times \rm{gen}_{h,m,y,z,\rm{e}}}{\omega} \times \rm{factor}_{y}^{\rm{var}} 
  \\
  \\
  \rm{cost}_{\rm{line}}^{\rm{var}} &= \frac{\sum_{h,m,y,z_s,z_o}C_{y,z_s,z_o}^{\rm{line-var}}\times \rm{export}_{h,m,y,z_s,z_o}}{\omega} \times \rm{factor}_{y}^{\rm{var}} 
  \\
  \\
  \rm{cost}^{\rm{fuel}} & = \frac{\sum_{h,m,y,z,\rm{e}}C_{y,z,\rm{e}}^{\rm{fuel}}\times \rm{gen}_{h,m,y,z,\rm{e}}}{\omega} \times \rm{factor}_{y}^{\rm{var}} 
  \\
  \\
  \rm{cost}_{\rm{tech}}^{\rm{fix}} &= \sum_{y,z,\rm{e}}C_{y,z,\rm{e}}^{\rm{tech-fix}}\times \rm{cap}_{y,z,\rm{e}}^{\rm{existing-tech}}\times \rm{factor}_{y}^{\rm{fix}} \\
  \\
  \rm{cost}_{\rm{line}}^{\rm{fix}} &= \sum_{y,z_s,z_o}C_{y,z_s,z_o}^{\rm{line-fix}}\times \rm{cap}_{y,z_s,z_o}^{\rm{existing-line}}\times L_{z_s,z_o}\times \rm{factor}_{y}^{\rm{fix}} \times 0.5 \\
  \\
  \rm{cost}_{\rm{tech}}^{\rm{inv}} &=  \sum_{y,z,\rm{e}}C_{y,z,\rm{e}}^{\rm{tech-inv}}\times \rm{cap}_{y,z,\rm{e}}^{\rm{tech-inv}}\times \rm{factor}_{y}^{\rm{inv}} \\
  \\
  \\
  \rm{cost}_{\rm{line}}^{\rm{inv}} &= \sum_{y,z_s,z_o}C_{y,z_s,z_o}^{\rm{line-inv}}\times \rm{cap}_{y,z_s,z_o}^{\rm{line-inv}}\times L_{z_s,z_o}\times \rm{factor}_{y}^{\rm{inv}} \times 0.5

where :math:`L_{z_s,z_o}` is the length of the line. The fixed O&M cost and the capital cost of a line are multiplied by 0.5 because each line has one entry for each direction. The variable O&M cost applies to the flow in each direction, and has no such factor.

Factors
+++++++

To account for the variable factor, fixed factor, and capital factor, we need to convert all future costs to their net present value. This means adjusting for the time value of money so that all costs are expressed in terms of today's dollars. 

We also assume that variable cost and fixed cost for non-modelled years are assumed to be equal to the cost of the last modelled year preceding them. This allows for consistent comparison across different time periods and technologies.

**Variable Factor**

.. image:: ./_static/varcost.png
  :width: 278
  :align: center
  :alt: Calculation of variable costs

Given the following:

* Variable cost of modeled year: :math:`B`
* Discount rate: :math:`r`
* Offset from the NPV discounting base year (:math:`y_\text{min} = y_\text{base}` when ``general_parameters.base_year`` is set, otherwise the first modeled year): :math:`m_y = y - y_\text{min}`
* Stage length represented by modeled year :math:`y`: :math:`k_y = \Delta Y_y` (the interval :math:`[y, y_\text{next})` to the next modeled year, supporting both uniform and non-uniform planning-year grids, with :math:`\Delta Y_{y_\text{max}} = 1`)

The total present value can be calculated as follows:

.. math::

  \text{total present value} &= \frac{B}{(1+r)^{m_y}} + \frac{B}{(1+r)^{m_y+1}} + \cdots + \frac{B}{(1+r)^{m_y+k_y-1}} \\
  \\
  &= B(1+r)^{1-m_y}\frac{1-(1+r)^{-k_y}}{r}

And we can calculate the variable factor as follows:

.. math::

  \text{factor}_{y}^\text{var} &= (1+r)^{1-m_y}\frac{1-(1+r)^{-k_y}}{r} \\
  \\
  m_{y} &= y - y_\text{min} \\
  \\
  k_{y} &= \Delta Y_y

**Fixed Factor**

We can equate the fixed factor with the variable factor as follows:

.. math:: \text{factor}_{y}^\text{fix} = \text{factor}_{y}^\text{var}

**Investment Factor**

.. image:: ./_static/invcost.png
  :width: 400
  :align: center
  :alt: Calculation of investment costs

Given the following:

* Weighted Average Cost of Capital (WACC, or otherwise known as the interest rate): :math:`i`
* Discount rate: :math:`r`
* Offset from the NPV discounting base year (:math:`y_\text{min} = y_\text{base}` when ``general_parameters.base_year`` is set, otherwise the first modeled year): :math:`m = y - y_\text{min}`
* Depreciation period (asset lifetime): :math:`n`
* Remaining horizon length from :math:`y` through :math:`y_\text{max}` (inclusive): :math:`k = y_\text{max} - y + 1`

An upfront capital outlay :math:`P` is amortized over its lifetime :math:`n` at rate :math:`i` into an equal annual payment :math:`A` using the capital recovery factor (CRF):

.. math::

  A = P \cdot \text{CRF}(i, n) = P\frac{i}{1-(1+i)^{-n}}

To keep investment annuities on the exact same discounting grid as annual operational and fixed costs (where calendar year :math:`\tau` carries discount weight :math:`(1+r)^{-(\tau - y_\text{min})}` and the base year :math:`y_\text{min}` has weight 1), only the :math:`H = \min(n, k)` annual payments falling within the planning horizon :math:`[y, y_\text{max}]` are summed:

.. math::

  \text{net present value} = \sum_{\tau = y}^{y + H - 1} \frac{A}{(1+r)^{\tau - y_\text{min}}} = A (1+r)^{1-m} \frac{1-(1+r)^{-H}}{r}

And we can calculate the investment factor as follows:

.. math::

  \text{factor}_{y}^\text{inv} = \frac{i}{1-(1+i)^{-n}}\times\frac{1-(1+r)^{-\min(n,k)}}{r(1+r)^{m-1}} \\
  \\

Constraints
-----------

Retirement
++++++++++

Existing capacity blocks are indexed by commissioning year :math:`cy` (in ``tech_existing.csv`` and ``transmission_existing.csv``) and retire once :math:`y \ge cy + T_{e,cy}` (or :math:`y \ge cy + T_{\rm{line}}`). Newly built capacity added in modeled year :math:`y_{\rm{pre}}` remains in service while :math:`y_{\rm{pre}} \le y < y_{\rm{pre}} + T`.

The existing capacity for each year, in each zone, for each technology, is as follows:

.. math::

  {\rm{cap}}_{y,z,e}^{\rm{existingtech}}=\sum_{cy:\, cy \le y < cy + T_{e,cy}}{{\rm{CAP}}}_{cy,z,e}^{\rm{inittech}}+\sum_{y_{\rm{pre}} \le y:\, y < y_{\rm{pre}} + T_{e,y_{\rm{pre}}}}{{\rm{cap}}_{y_{\rm{pre}},z,e}^{\rm{invtech}}}\quad\forall y,z,e \\
  \\

The existing capacity of the transmission lines for each year, from :math:`z_{\rm{from}}` zone to :math:`z_{\rm{to}}` zone, is as follows:

.. math::

  {\rm{cap}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{existingline}}=\sum_{cy:\, cy \le y < cy + T_{\rm{line}}}{{\rm{CAP}}}_{cy,z_{\rm{from}},z_{\rm{to}}}^{\rm{initline}}+\sum_{y_{\rm{pre}} \le y:\, y < y_{\rm{pre}} + T_{\rm{line}}}{{\rm{cap}}_{y_{\rm{pre}},z_{\rm{from}},z_{\rm{to}}}^{\rm{invline}}}\quad\forall y,z_{\rm{from}}\neq z_{\rm{to}}\\
  \\

Carbon Emission
+++++++++++++++

The model computes the carbon emissions for each year, based on the sum of carbon emissions from each zone, and from each technology as follows:

.. math::

  {\rm{carbon}}_y=\sum_{e\in\mathcal{E}}\sum_{z\in\mathcal{Z}}\sum_{m\in\mathcal{M}}\sum_{h\in\mathcal{H}}\left({{\rm{CARBON}}}_{y,z,e}\times {\rm{gen}}_{h,m,y,z,e}\right)\quad\forall y \\
  \\


The calculated carbon emission for each year lower than its upper bound, as follows:

.. math::

  {\rm{carbon}}_y\le{\overline{{\rm{CARBON}}}}_y\quad\forall y \\
  \\

Power Balance
+++++++++++++

The model computes the power balance for each hour, in each time period, for each year, and in each zone, as follows:

.. math::

  {{\rm{DEMAND}}}_{h,m,y,z}\times\Delta h = \sum_{z_{\rm{from}}\in {\mathcal{Z}}\backslash{\{z\}}}{{\rm{import}}_{h,m,y,z_{\rm{from}},z}} - \sum_{z_{\rm{to}}\in {\mathcal{Z}}\backslash{\{z\}}}{{\rm{export}}_{h,m,y,z,z_{\rm{to}}}}\\
  \\
  + \sum_{e\in {\mathcal{E}}}{{\rm{gen}}_{h,m,y,z,e}} - \sum_{e\in {\mathcal{STOR}}}{{\rm{charge}}_{h,m,y,z,e}}\quad\forall h,m,y,z
  \\

Transmission
+++++++++++++++++

We simplify the transmission of electricity as a transportation model. The model computes the transmission loss for each hour, in each time period, for each year, from :math:`z_{\rm{from}}` zone to :math:`z_{\rm{to}}` zone, as follows:

.. math::

  {\rm{import}}_{h,m,y,z_{\rm{from}},z_{\rm{to}}}={\rm{export}}_{h,m,y,z_{\rm{from}},z_{\rm{to}}}\times\eta_{z_{\rm{from}},z_{\rm{to}}}^{\rm{trans}}\quad\forall h,m,y,z_{\rm{from}}\neq z_{\rm{to}} \\
  \\

This model assumes that the transmitted power of each transmission line is only constrained by the transmission capacity between two zones as follows:

.. math::

  {\rm{import}}_{h,m,y,z_{\rm{from}},z_{\rm{to}}}&\le {\rm{cap}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{existingline}}\times\Delta h\quad\forall h,m,y,z_{\rm{from}}\neq z_{\rm{to}} \\
  \\
  {\rm{export}}_{h,m,y,z_{\rm{from}},z_{\rm{to}}}&\le {\rm{cap}}_{y,z_{\rm{from}},z_{\rm{to}}}^{\rm{existingline}}\times\Delta h\quad\forall h,m,y,z_{\rm{from}}\neq z_{\rm{to}} \\
  \\

Power Output
++++++++++++++

For non-hydropower technologies, per-timestep generation (:math:`{\rm{gen}}_{h,m,y,z,e}`, in MWh) is bounded uniformly by the per-unit availability profiles :math:`p_{e,z,y,m,h}^{\min}` (``tech_min_gen_profile.csv``, default 0) and :math:`p_{e,z,y,m,h}^{\max}` (``tech_max_gen_profile.csv``, default 1; capacity factor for VRE):

.. math::

  p_{e,z,y,m,h}^{\min}\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\times\Delta h\le{\rm{gen}}_{h,m,y,z,e}\le p_{e,z,y,m,h}^{\max}\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\times\Delta h\quad\forall h,m,y,z,e\notin {\mathcal{HYDRO}} \\
  \\

For hydropower stations (``carrier='hydro'`` with ``isinflow=true``), plant-level hydropower generation is determined through the reservoir physics and iterative water-head update, bounded between guaranteed minimum output (:math:`{\underline{{\rm{POWER}}}}_s^{\rm{hydro}}`) and nameplate capacity (:math:`{{\rm{CAP}}}_s^{\rm{hydro}}`):

.. math::

  {\underline{{\rm{POWER}}}}_s^{\rm{hydro}}\times\Delta h\le{\rm{gen}}_{h,m,y,z,s}\le{{\rm{CAP}}}_s^{\rm{hydro}}\times\Delta h\quad\forall s,h,m,y \\
  \\

Power output variation
++++++++++++++++++++++++++

Generation changes across successive timesteps are constrained by per-technology ramp-up (:math:`{R}_e^{\rm{up}}`) and ramp-down (:math:`{R}_e^{\rm{down}}`) limits:

.. math::

  {\rm{gen}}_{h,m,y,z,e}-{\rm{gen}}_{h-1,m,y,z,e}&\le{{R}}_e^{\rm{up}}\times\Delta h\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\times\Delta h\quad\forall h>h_{\rm{start}},m,y,z,e \\
  \\
  {\rm{gen}}_{h-1,m,y,z,e}-{\rm{gen}}_{h,m,y,z,e}&\le{{R}}_e^{\rm{down}}\times\Delta h\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\times\Delta h\quad\forall h>h_{\rm{start}},m,y,z,e \\
  \\

where :math:`R_e^{\rm{up}}` and :math:`R_e^{\rm{down}}` are the allowed maximum ramping up and down rates of technology :math:`e` per hour, expressed as a fraction of the existing installed capacity of technology :math:`e`.

Energy storage
+++++++++++++++

For a symmetric energy storage technology :math:`e\in{\mathcal{STOR}}` sharing a single bidirectional inverter / power-conversion interface, the combined grid-side charging (:math:`{\rm{charge}}_{h,m,y,z,e}`) and discharging (:math:`{\rm{gen}}_{h,m,y,z,e}`) throughput in each timestep cannot exceed the available installed power capacity:

.. math::

  {\rm{charge}}_{h,m,y,z,e}+{\rm{gen}}_{h,m,y,z,e}\le {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\times p_{e,z,y,m,h}^{\max}\times\Delta h\quad\forall h,m,y,z,e\in {\mathcal{STOR}} \\
  \\

Changes in stored electricity (:math:`{\rm{storage}}_{h,m,y,z,e}^{\rm{energy}}`) across successive periods are balanced by grid-side charging and discharging, accounting for charging efficiency (:math:`\eta_{y,e}^{\rm{in}}`) and discharging efficiency (:math:`\eta_{y,e}^{\rm{out}}`), and discharging cannot exceed the energy stored at the end of the previous timestep:

.. math::

  {\rm{storage}}_{h,m,y,z,e}^{\rm{energy}}-{\rm{storage}}_{h-1,m,y,z,e}^{\rm{energy}}&={\rm{charge}}_{h,m,y,z,e}\times\eta_{y,e}^{\rm{in}}-{\rm{gen}}_{h,m,y,z,e}/\eta_{y,e}^{\rm{out}}\quad\forall h,m,y,z,e\in {\mathcal{STOR}} \\
  \\
  {\rm{gen}}_{h,m,y,z,e}/\eta_{y,e}^{\rm{out}}&\le {\rm{storage}}_{h-1,m,y,z,e}^{\rm{energy}}\quad\forall h,m,y,z,e\in {\mathcal{STOR}} \\
  \\

The initial stored electricity at the prior-hour anchor (:math:`h=h_0`) is set as a fraction (:math:`{{\rm{STORAGE}}}_{m,y,z,e}^{\rm{energy}}`) of maximum energy capacity, and instantaneous storage cannot exceed maximum energy capacity:

.. math::

  {\rm{storage}}_{h_0,m,y,z,e}^{\rm{energy}}&={{\rm{STORAGE}}}_{m,y,z,e}^{\rm{energy}}\times{{\rm{EP}}}_e\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\quad\forall m,y,z,e\in {\mathcal{STOR}} \\
  \\
  {\rm{storage}}_{h,m,y,z,e}^{\rm{energy}}&\le{{\rm{EP}}}_e\times {\rm{cap}}_{y,z,e}^{\rm{existingtech}}\quad\forall h,m,y,z,e\in {\mathcal{STOR}} \\
  \\

In capacity-expansion mode (CEM), cyclical terminal storage enforces :math:`{\rm{storage}}_{h_{\rm{end}},m,y,z,e}^{\rm{energy}} = {\rm{storage}}_{h_0,m,y,z,e}^{\rm{energy}}`. In rolling-horizon production cost modeling (PCM), when ``pcm_parameters.terminal_storage_penalty`` :math:`> 0`, a non-negative shortfall slack :math:`{\rm{shortfall}}_{m,y,z,e}` enforces the soft terminal target :math:`{\rm{storage}}_{h_{\rm{end}},m,y,z,e}^{\rm{energy}} + {\rm{shortfall}}_{m,y,z,e} \ge {{\rm{STORAGE}}}^{\rm{target}}_{z,e}\times{{\rm{EP}}}_e\times{\rm{cap}}_{y,z,e}^{\rm{existingtech}}` priced in the objective to prevent artificial end-of-window drawdown.

Water balance
+++++++++++++++

Similar to the storage technologies, changes in reservoir storage (:math:`{\rm{storage}}_{s,h,m,y}^{\rm{reservoir}}`) in two successive periods should be balanced by total inflow (:math:`{\rm{inflow}}_{s,h,m,y}^{\rm{total}}`) and total outflow (:math:`{\rm{outflow}}_{s,h,m,y}^{\rm{total}}`):

.. math::

  {\rm{storage}}_{s,h,m,y}^{\rm{reservoir}}-{\rm{storage}}_{s,h-1,m,y}^{\rm{reservoir}}=\Delta h\times3600\times\left({\rm{inflow}}_{s,h,m,y}^{\rm{total}}-{\rm{outflow}}_{s,h,m,y}^{\rm{total}}\right)\quad\forall s,h,m,y \\
  \\

Here :math:`{\rm{inflow}}_{s,h,m,y}^{\rm{total}}` consists of two parts: the total outflow received from all immediate upstream reservoirs (:math:`\sum_{{\rm{su}}\in {\mathcal{IU}}_s}{{\rm{outflow}}_{{\rm{su}},h-\tau_{{\rm{su}},s},m,y}^{\rm{total}}}`) and the net inflow (also called incremental inflow) of the drainage area controlled by this hydropower reservoir (:math:`{{\rm{INFLOW}}}_{s,h,m,y}^{\rm{net}}`), which can be expressed as follows:

.. math::

  {\rm{inflow}}_{s,h,m,y}^{\rm{total}}={{\rm{INFLOW}}}_{s,h,m,y}^{\rm{net}}+\sum_{{\rm{su}}\in {\mathcal{IU}}_s}{{\rm{outflow}}_{{\rm{su}},h-\tau_{{\rm{su}},s},m,y}^{\rm{total}}}\quad\forall s,h,m,y \\
  \\

Note that PREP-SHOT assumes a constant water travel (or propagation) time (:math:`{\tau}_{{\rm{su}},s}`). The total outflow of each reservoir consists of three parts: upstream water withdrawal (i.e., water used for non-hydro purposes such as agriculture irrigation and urban water supply) (:math:`{\rm{outflow}}_{s,h,m,y}^{\rm{withdraw}}`), generation flow (i.e., water flow through the turbines of the hydropower plant) (:math:`{\rm{outflow}}_{s,h,m,y}^{\rm{gen}}`) and spillage flow (i.e., water spilled over the spillways)  (:math:`{\rm{outflow}}_{s,h,m,y}^{\rm{spillage}}`):

.. math::

  {\rm{outflow}}_{s,h,m,y}^{\rm{total}}={\rm{outflow}}_{s,h,m,y}^{\rm{withdraw}}+{\rm{outflow}}_{s,h,m,y}^{\rm{gen}}+{\rm{outflow}}_{s,h,m,y}^{\rm{spillage}}\quad\forall s,h,m,y \\
  \\

Reservoir outflow
++++++++++++++++++

The generation flow and spillage flow of the reservoir are limited by the maximum outflow capacity of turbines (:math:`{\rm{OUTFLOW}}_s^{\rm{gen}}`) and spillway (:math:`{\rm{OUTFLOW}}_s^{\rm{spillage}}`), respectively. The sum of these two parts also needs to meet the minimum outflow required (:math:`{{\rm{OUTFLOW}}}_s`) for other purposes (e.g., ecological flow, shipping flow). These constraints are summarized as:

.. math::

  {\rm{outflow}}_{s,h,m,y}^{\rm{gen}}&\le{\rm{OUTFLOW}}_s^{\rm{gen}}\quad\forall s,h,m,y\\
  \\
  {\rm{outflow}}_{s,h,m,y}^{\rm{spillage}}&\le{\rm{OUTFLOW}}_s^{\rm{spillage}}\quad\forall s,h,m,y\\
  \\
  {{\rm{OUTFLOW}}}_s & \le {\rm{outflow}}_{s,h,m,y}^{\rm{gen}}+{\rm{outflow}}_{s,h,m,y}^{\rm{spillage}}\quad\forall s,h,m,y \\
  \\

Reservoir storage
++++++++++++++++++

The initial (when :math:`h=h_{\rm{start}}`) and terminal (when :math:`h=h_{\rm{end}}`) storage (:math:`{\rm{storage}}_{s,h=h_{\rm{start}},m,y}^{\rm{reservoir}}` and :math:`{\rm{storage}}_{s,h=h_{\rm{end}},m,y}^{\rm{reservoir}}`) of hydropower reservoir in each month of each year should be assigned as:

.. math::

  {\rm{storage}}_{s,h=h_{\rm{start}},m,y}^{\rm{reservoir}}={{\rm{STORAGE}}}_{s,m,y}^{\rm{initreservoir}}\quad\forall s,m,y \\
  \\
  {\rm{storage}}_{s,h=h_{\rm{end}},m,y}^{\rm{reservoir}}={{\rm{STORAGE}}}_{s,m,y}^{\rm{endreservoir}}\quad\forall s,m,y
  \\

The reservoir storage is bounded between the maximum (:math:`{\overline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}`) and minimum storage (:math:`{\underline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}`) depending on the functions (e.g., flood control, recreation, and water supply) of the reservoir:

.. math::

  {\underline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}\le {\rm{storage}}_{s,h,m,y}^{\rm{reservoir}}\le{\overline{{\rm{STORAGE}}}}_s^{\rm{reservoir}}\quad\forall s,h,m,y
  \\

Optional Modeling Extensions
----------------------------

The modules below are opt-in via ``config.json`` or optional CSV files. See :doc:`api/prepshot._model` for implementation details.

DC Optimal Power Flow and Preventive N-1 Security
+++++++++++++++++++++++++++++++++++++++++++++++++

When ``dc_parameters.is_dc_flow=true``, net inter-zone flows are coupled to nodal phase angles :math:`\theta_{h,m,y,z}\in[-\pi,\pi]` (with :math:`\theta_{h,m,y,z_{\rm{ref}}}=0`) via line susceptance :math:`b_{z_1,z_2}`:

.. math::

  {\rm{export}}_{h,m,y,z_1,z_2}-{\rm{export}}_{h,m,y,z_2,z_1}=b_{z_1,z_2}\left(\theta_{h,m,y,z_1}-\theta_{h,m,y,z_2}\right)\Delta h

When ``dc_parameters.is_n1_secure=true``, each contingency :math:`c` listed in ``transmission_contingencies.csv`` adds post-contingency phase angles :math:`\theta^{(c)}` and line flows :math:`{\rm{export}}^{(c)}` (with the outaged line forced to zero) that must satisfy DC power flow, thermal limits, and nodal power balance under the same base-case dispatch :math:`{\rm{gen}}` and :math:`{\rm{charge}}`.

Multi-Product Operating Reserves
++++++++++++++++++++++++++++++++

When ``reserve_parameters.is_reserve=true``, eligible technologies provide named reserve products :math:`p` (upward products and ``*_down`` downward products) meeting zonal requirements :math:`\sum_e {\rm{reserve}}_{h,m,y,z,e,p} \ge {\rm{REQ}}_{z,y,p}\Delta h`. For non-storage technologies, headroom is shared per direction:

.. math::

  \sum_{p\in{\mathcal{P}}_{\rm{up}}}{\rm{reserve}}_{h,m,y,z,e,p}+{\rm{gen}}_{h,m,y,z,e}&\le{\rm{cap}}_{y,z,e}^{\rm{existingtech}}\cdot p_{e,z,y,m,h}^{\max}\cdot\Delta h \\
  \sum_{p\in{\mathcal{P}}_{\rm{down}}}{\rm{reserve}}_{h,m,y,z,e,p}&\le{\rm{gen}}_{h,m,y,z,e}-{\rm{cap}}_{y,z,e}^{\rm{existingtech}}\cdot p_{e,z,y,m,h}^{\min}\cdot\Delta h

For symmetric storage (:math:`e\in{\mathcal{STOR}}`), reserves account for bidirectional power headroom (adjusting both charging and discharging) and state-of-charge energy feasibility against :math:`S_{h-1}={\rm{storage}}_{h-1,m,y,z,e}^{\rm{energy}}`:

.. math::

  \sum_{p\in{\mathcal{P}}_{\rm{up}}}{\rm{reserve}}_{h,m,y,z,e,p}+{\rm{gen}}_{h,m,y,z,e}-{\rm{charge}}_{h,m,y,z,e}&\le\min\!\left({\rm{cap}}_{y,z,e}^{\rm{existingtech}}\cdot p^{\max}\cdot\Delta h,\;\eta_{y,e}^{\rm{out}} S_{h-1}\right) \\
  \sum_{p\in{\mathcal{P}}_{\rm{down}}}{\rm{reserve}}_{h,m,y,z,e,p}+{\rm{charge}}_{h,m,y,z,e}-{\rm{gen}}_{h,m,y,z,e}&\le\min\!\left({\rm{cap}}_{y,z,e}^{\rm{existingtech}}\cdot p^{\max}\cdot\Delta h,\;\frac{{\rm{cap}}_{y,z,e}^{\rm{existingtech}}\cdot{\rm{EP}}_e - S_{h-1}}{\eta_{y,e}^{\rm{in}}}\right)

Clustered Unit Commitment (MILP)
++++++++++++++++++++++++++++++++

When ``uc_parameters.is_uc=true``, each UC-eligible technology is modeled as a cluster of units of size :math:`U_e` MW with online, startup, and shutdown counts (:math:`u, v, w`; integer when ``uc_relaxation="integer"``, continuous when ``"continuous"``):

.. math::

  u_h - u_{h-1} &= v_h - w_h \\
  u_h U_e p^{\min}\Delta h \le {\rm{gen}}_h &\le u_h U_e p^{\max}\Delta h \\
  u_h \ge \sum_{i=0}^{T_e^{\rm{up}}-1} v_{h-i}, \qquad N^{\rm{units}} - u_h &\ge \sum_{i=0}^{T_e^{\rm{down}}-1} w_{h-i}

Startup and no-load costs (:math:`C_e^{\rm{su}} U_e v_h + C_e^{\rm{nl}} U_e u_h \Delta h`) are discounted by :math:`{\rm{factor}}_y^{\rm{var}} / \omega` in the objective.

Piecewise-Linear Heat Rates and Load Shedding
+++++++++++++++++++++++++++++++++++++++++++++

* **Heat rates** (``cost_parameters.is_piecewise_heat_rate=true``): generation is partitioned across convex segments :math:`{\rm{gen}} = \sum_k {\rm{gen}}^{(k)}` with :math:`{\rm{gen}}^{(k)} \le (f_k - f_{k-1}){\rm{cap}}^{\rm{existingtech}}\Delta h` and non-decreasing fuel-cost multipliers :math:`\mu_k`.
* **Load shedding** (``reliability_parameters.allow_load_shedding=true``): a non-negative unserved-load variable :math:`{\rm{lns}}_{h,m,y,z} \le {\rm{DEMAND}}_{h,m,y,z}\Delta h` enters the nodal power balance and is penalized at :math:`{\rm{VOLL}}` (discounted by :math:`{\rm{factor}}_y^{\rm{var}} / \omega`).

Project Finance (WACC) and Upfront Public-Debt Caps
+++++++++++++++++++++++++++++++++++++++++++++++++++

When ``finance_public_debt_ratio.csv`` is supplied, each technology's capital-recovery interest rate :math:`i` is computed as the tranche-weighted average of public debt, private debt, and residual private equity (:math:`1 - r^{\rm{pub}} - r^{\rm{priv}}`). System-wide and per-zone borrowing caps directly constrain the total undiscounted upfront public-debt principal incurred in each modeled year :math:`y` (in the same constant real-dollar currency basis as ``tech_investment_cost.csv``):

.. math::

  {\rm{public\_debt}}_{y,z,e} &= C_{y,z,e}^{\rm{invtech}}\times {\rm{cap}}_{y,z,e}^{\rm{invtech}}\times r_e^{\rm{pub}} \\
  \sum_{z,e}{\rm{public\_debt}}_{y,z,e} &\le \overline{D_y^{\rm{sys}}}, \qquad \sum_{e}{\rm{public\_debt}}_{y,z,e} \le \overline{D_{y,z}^{\rm{zone}}}
