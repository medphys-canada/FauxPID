# Algorithms

The following classes of algorithms are used in this application:
- [Field Size](#field-size)
- [Flatness](#flatness)
- [Symmetry](#symmetry)
- [The IEC region](#the-iec-region)
- [Sources](#sources)

## Field size

Contains two algorithms:
- [Field size](#field-size-1)
- [CAX Offset from Beam Center](#cax-offset-from-beam-center)

### Field size

The field size is calculated by FWXM with a default to Full Width Half Max (FWHM). Provisionary boundaries are found using the max of the full profile. If the CAX is within those bounds, the 100% max is set to the CAX value and the boundaries are found using this new max. Otherwise, the bounds are found using the max of the whole profile. 

Note that where the transition falls between two indices (as is almost always the case), the indices closer to beam center are taken as the boundary. 

### CAX Offset from Beam Center

The distance in mm from the CAX to the beam center, where the beam center is the midpoint between the two field edges found above. 

$$ \text{metric} = \text{beam center} - \text{CAX} $$

It is positive when the beam center is to the right of the CAX in the x profile, or below it in the y profile. 

## Flatness

Contains four algorithms:
- [Flatness Calculation by Variance](#flatness-calculation-by-variance)
- [Flatness Calculation by Ratio (IEC)](#flatness-calculation-by-ratio-iec)
- [Flatness Calculation by CAX Variance](#flatness-calculation-by-cax-variance)
- [Flatness Calculation by CAX Ratio](#flatness-calculation-by-cax-ratio)

### Flatness Calculation by Variance

This is expressed as a percent value calculated over 80% of the field size. 
Uses the formula: 

$$ \text{metric} = \left( \frac{MAX-MIN}{MAX + MIN} \right) \cdot 100 $$
where $MAX$ is the maximum value in the region of interest (80% of field size) and $MIN$ is the minimum value in the region of interest. 

This should be almost exactly the same to pylinac's Flatness (Difference) metric. The difference comes from off-by-one edge choices and possible other configuration choices. 

This formula comes from Sun Nuclear's IC Profiler Help under Flatness Calculation by Variance. It is also equation (1) of [AAPM TG-45](#sources). 

### Flatness Calculation by Ratio (IEC)

This determines the flatness of the radiation profile, expressed as a percent value and calculated over [the IEC region](#the-iec-region), taken about the CAX. 

The Ratio (IEC) flatness calculation is
$$\text{metric} = \left( \frac{MAX}{MIN} \right) \cdot 100$$
where $MAX$ is the maximum over that region and $MIN$ is the minimum. 

Note that pylinac's Flatness (Ratio) metric uses the same formula but considers 80% of the field as the region of interest. 

This method is known as the IEC one, but it was not checked against the standard. See [the IEC region](#the-iec-region). 

### Flatness Calculation by CAX Variance

This method simply finds the maximum difference normalized to the CAX. 

$$ \text{metric} =\frac{\text{MAX}-\text{MIN}}{CAX}$$

where MAX is the maximum in a region, MIN is the minimum in a region, and CAX is the value at the central axis. The region used is the whole field. 

Because the region reaches the field edges, where the dose is about half of the CAX value, the penumbra sets most of this metric. It is about 0.5 even for a flat field with realistic edges. 

This formula comes from Sun Nuclear's IC Profiler Help under CAX Variance Flatness calculations. It may also be used with Varian's OEM analysis protocol. 

### Flatness Calculation by CAX Ratio

$$\text{metric} = \frac{MAX}{CAX}$$

where MAX is the maximum value within 90% of the field size and CAX is the value at CAX. 

This formula comes from Sun Nuclear's IC Profiler Help under CAX Ratio Flatness.

## Symmetry

Contains three algorithms:
- [Symmetry Calculation by CAX Point Difference](#symmetry-calculation-by-cax-point-difference)
- [Symmetry Calculation by Point Ratio (IEC 976)](#symmetry-calculation-by-point-ratio-iec-976)
- [Symmetry Calculation by Area](#symmetry-calculation-by-area)

### Symmetry Calculation by CAX Point Difference

This algorithm is found using the formula:

$$ \text{metric} = \frac{D_{sym} - D_{j}}{D_{CAX}} \cdot 100\% $$

where $D_{j}$ is the value at a position $j$ to the right of the CAX (below it in the y profile) and $sym$ is the position symmetrical to $j$ with respect to the CAX. The position $j$ is chosen to create the largest difference, within 80% of the field size. 

It is negative when the right (or lower) side is higher. This is the opposite of [Symmetry Calculation by Area](#symmetry-calculation-by-area). Note that some use this formula to find symmetry for an arbitrary or user chosen $j$. 

This formula comes from Sun Nuclear's IC Profiler Help under CAX Point Difference Symmetry. 

### Symmetry Calculation by Point Ratio (IEC 976)

This determines the symmetry of the radiation profile, expressed as a percent value and calculated over [the IEC region](#the-iec-region), taken about the beam center. The formula is:

$$ \text{metric} = \frac{D_{j}}{D_{sym}} \cdot 100\%$$

Where $D_j$ is the value at position $j$ and $sym$ is symmetrical to $j$ with respect to the beam center. The position $j$ is chosen to create the largest difference (where $D_j > D_{sym}$). Note that some use this formula to find symmetry for an arbitrary or user chosen $j$. 

It is the larger value over the smaller, so it is never below 100 and does not say which side is higher. 

This formula is given by Sun Nuclear's IC Profiler Help under Point Ratio (IEC) Symmetry. It was not checked against the standard. "IEC 976" stays in the metric's name because the name is a key in the results. 

### Symmetry Calculation by Area

This method compares the "area" under the profile between the two halves of the field, split at the beam center, within 80% of the field size. The formula is 

$$ \text{metric} = \frac{RS -LS}{RS + LS} \cdot 200\%$$

where RS is the right sum and LS is the left sum. Each sum is calculated using trapezoidal integration between each measured point on the left of the beam center and the right of the beam center to find the LS and RS respectively. 

It is positive when the right (or lower) side is higher. 

This formula comes from Sun Nuclear's IC Profiler Help under Area Symmetry. 

## The IEC region

The two IEC metrics use a portion of the field determined by the size of the field. If the size of the whole field is $X$, then the region is

If $X \le$ 10 cm: X - 2 cm

If 10 cm $< X \le$ 30 cm: X * 0.8

If $X >$ 30 cm: X - 6 cm

Each side of the field gives up half of the reduction, so the margins at the two edges are equal even when the field is off center. For example, a 10 cm field is assessed over 8 cm, 1 cm in from each edge. 

The rule is meant for fields larger than 5 cm; the code also uses it for smaller ones. A field smaller than 2 cm has no region left: the flatness metric then reports an error, and the symmetry metric returns 100, which means nothing. 

This region is commonly attributed to IEC 60976. The standard was not consulted, so do not take it from here as the standard's own definition. 

Versions up to 0.1.2 applied the rule to each half of the field instead, so a 10 cm field was assessed over 6 cm. Results of both IEC metrics from those versions differ for fields smaller than 20 cm or larger than 30 cm. 

## Sources

- **IC Profiler Help**: Sun Nuclear Corporation, the help of the IC Profiler software. The edition used was not recorded. 
- **AAPM TG-45**: R. Nath et al., *AAPM code of practice for radiotherapy accelerators*, Med. Phys. 21(7), 1093-1121 (1994). <https://doi.org/10.1118/1.597398>
- **pylinac**: <https://pylinac.readthedocs.io/>

Not consulted: IEC 60976, *Medical electrical equipment - Medical electron accelerators - Functional performance characteristics*. 
