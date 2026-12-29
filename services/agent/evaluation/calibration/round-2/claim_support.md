# Claim support: hand labels

20 sentences picked at random from `2026-12-28-report-gemini-3.6-flash.jsonl`.

After `label:` write **supported**, **partial** or **unsupported** (or s / p / u).
Judge only from the quotes shown, not from what you know about the topic.

- **supported**: everything the sentence says is in the quotes, or follows directly from them.
- **partial**: the main point is there, but the sentence adds something: a number, a stronger word,
  a wider scope, a cause or a detail.
- **unsupported**: the quotes don't back the main point, or contradict it.

Check every detail, not just the main point. Each of these makes a sentence **partial**:

- a place, date, organisation, programme or acronym no quote mentions (e.g. "in Benin City");
- a label the quotes don't give: "peer-reviewed", "cost-effective", "improved";
- a wider scope: "all sources", "across Nigeria", "consistently";
- a cause or consequence the quotes don't state.
  Rewording is fine. If you know a detail is true but no quote says it, it is still partial.

`note:` is optional: a few words on why, useful when you disagree with the judge later.

---

## p01 · ng-ai-health-regulation · Detailed analysis

**Sentence:** The provided records note that general data protection builds upon the Nigeria Data Protection Act (NDPA) 2023, which classifies health status information as sensitive personal data.

**Quotes:**

> [3] (independent.ng) On patient privacy, Salako said the government was working to develop sector-specific regulations for health data, building on the Nigeria Data Protection Act 2023. He said the proposed rules would address issues including the secondary use of clinical data for public health purposes, anonymisation standards and consent frameworks.

label: partial
note: I can't find the exact quote in the citation

---

## p02 · ng-antibiotic-resistance · Detailed analysis

**Sentence:** A separate study in Lagos multispecialty private hospitals found that 29.0% of Gram-negative bacilli (GNB) were carbapenem-resistant (CR-GNB), with significantly higher rates recorded in intensive care and oncology units.

**Quotes:**

> [5] (pmc.ncbi.nlm.nih.gov) Of 317 GNB, 29.0% (n = 92) were CR-GNB. Significantly higher numbers of CR-GNB were reported from the intensive care unit and oncology department ( p = 0.009). Of all CR-GNB, 17 isolates (18.5%) were classified as presumptive CP-GNB. In this subgroup, resistance rates of ampicillin/sulbactam (100.0%) and trimethoprim/sulfamethoxazole (100.0%) were highest. Ten (10) CP-GNB were confirmed, representing 3.15% of all GNB tested. Seven isolates of New Delhi Metallo-β-lactamase ( bla NDM ) were found among P. aeruginosa , K. pneumoniae , E. coli , and . baumannii .

label: partial
note: No mention of lagos

---

## p03 · ng-antimalarial-resistance · Detailed analysis

**Sentence:** Recommendations emphasize strengthening and formalizing the use of multiple first-line therapies (MFT) within Nigeria's national malaria strategic framework.

**Quotes:**

> [8] (pmc.ncbi.nlm.nih.gov) The policy implications for Nigeria are specific and time-sensitive. The WHO’s 2024 implementation guide on multiple first-line therapies provides a framework to diversify treatment pressure... Although the use of multiple first-line ACTs is not entirely novel in the Nigerian context, Nigeria’s national malaria strategic framework would benefit from strengthening and formalising this practice

label: supported
note:

---

## p04 · ng-counterfeit-medicine-detection · Key findings

**Sentence:** **Spectrometer Impact:** Deployment of handheld spectrometers in Lagos correlates with a statistically significant reduction in anti-malarial drugs failing quality control.

**Quotes:**

> [8] (aei.org) we analyze anti-malarial drug samples procured randomly from pharmacies in the largest city in Nigeria, the port of Lagos prior to and after the spectrometers were deployed. There is a statistically significant drop in the number of drugs failing quality control tests after the spectrometers were introduced

label: supported
note:

---

## p05 · ng-epharmacy-regulation · Detailed analysis

**Sentence:** Every online pharmacy must operate as an offshoot of a licensed physical community pharmacy.

**Quotes:**

> [2] (medicalworldnigeria.com) Every Online Pharmacy will be an offshoot of a physical licensed Community Pharmacy, such as is the global trend. While, individuals that do not have a retail Pharmacy base will have a physical office and Superintendent Pharmacist in order to facilitate regulation, monitoring and enforcement of the practice.

label: supported
note:

---

## p06 · ng-llm-local-languages · Executive summary

**Sentence:** Human evaluation of the N-ATLaS-LLM model shows average accuracy scores of 4.23/5.0 for English, 3.92/5.0 for Igbo, 3.72/5.0 for Hausa, and 3.13/5.0 for Yoruba, while Nigerian Pidgin was not evaluated in this benchmark.

**Quotes:**

> [1] (hf.co) | Accuracy | 4.23/5.0 | 3.72/5.0 | 3.13/5.0 | 3.92/5.0 |

label: partial
note: The numbers are there but the language is not in the citation

---

## p07 · ng-pharmacogenomics-efavirenz · Executive summary

**Sentence:** Evidence from the international ENCORE1 trial (in which approximately one-third of participants were African) supports reducing the standard efavirenz dose from 600 mg to 400 mg daily, as 400 mg demonstrated non-inferior virological efficacy while significantly reducing side effects and treatment discontinuations.

**Quotes:**

> [6] (i-base.info) This was an international study and approximately one third of participants were African, one third were Asian and one third were white. [...] At week 48, there were no significant differences by ITT analysis, with 94% vs 92% of patients having undetectable viral load in the 400 mg vs 600 mg group respectively

> [7] (i-base.info) significantly fewer patients discontinued treatment due to efavirenz-related side effects (rash, CNS, GI but not psychiatric) from the 400 mg arm (1.9% vs 5.8%; difference -3.9 (95%CI: -6.96, -0.95); p = 0.01) and fewer patients reported these side effects (37% vs 47%; difference -10.5% (95%CI: -18.2, -2.8); p=0.008).

label: partial
note: The quote didn't mention they supported reducing the standard efavirenz

---

## p08 · ng-pharmacovigilance · Executive summary

**Sentence:** However, digital reporting has not yet resolved national under-reporting; total ADR submission rates remain below the WHO benchmark of 200 reports per million population.

**Quotes:**

> [5] (nafdac.gov.ng) However, underreporting remains a significant challenge, with current national reporting levels falling short of the WHO-recommended benchmark of 200 ADR reports per million population.

> [6] (nafdac.gov.ng) underreporting remains a significant challenge, with current national reporting levels falling short of the WHO-recommended benchmark of 200 ADR reports per million population.

label: partial
note: No mention of digital reporting in the quotes

---

## p09 · ng-sickle-cell-poc-tests · Key findings

**Sentence:** Scaling POC tests across Nigeria is hindered by device-specific technical limitations, training requirements, data management demands, and the necessity of confirmatory testing for discordant results.

**Quotes:**

> [5] (pmc.ncbi.nlm.nih.gov) Our study reveals an overall accuracy of 99.1%, but also highlights the importance of rigorous data collection, staff training and accurate confirmatory testing.

> [6] (pmc.ncbi.nlm.nih.gov) For example, although the Sickledex10 can indicate the absence or presence of HbS, it cannot differentiate SCD from sickle cell trait. It also gives unreliable results in the newborn. Another variant of the Sickledex method that uses the differential diffusion of the various hemoglobin genotypes requires other expensive accessories to function optimally and may not be able to clearly differentiate the diffusion patterns of some Hb variants.11 Similarly, SickleSCAN12 has been associated with inconsistent visualization of HbA while the recently-developed HemeChip requires continuous electricity supply and huge financial cost to function.13

label: partial
note:

---

## p10 · ng-tb-ai-screening · Conflicting evidence and limitations

**Sentence:** **Unreported financial metrics:** Although the evidence notes that AI triage reduces workload burdens on radiologists and optimizes test allocation, specific financial data—such as exact cost savings per case detected compared to traditional manual radiologist readings—are not provided in the evidence.

**Quotes:**

> [3] (journals.plos.org) Many high burden settings lack sufficient radiology personnel in the public sector to rapidly interpret high volumes of chest x-rays [3]. Most images in TB screening show no anomalies or very early disease and are thus time-consuming to read and score [7]. Computer-assisted digital chest x-ray scoring technology has potential to rapidly identify those with a high pre-test probability of TB from among a large volume of healthy persons so that a feasible sub-set can be tested.

label: partial
note:

---

## p11 · ng-ai-health-regulation · Executive summary

**Sentence:** To complement these, the government is working on health-sector-specific data privacy rules addressing consent, data anonymisation, and secondary clinical data use.

**Quotes:**

> [3] (independent.ng) On patient privacy, Salako said the government was working to develop sector-specific regulations for health data, building on the Nigeria Data Protection Act 2023. He said the proposed rules would address issues including the secondary use of clinical data for public health purposes, anonymisation standards and consent frameworks.

label: supported
note:

---

## p12 · ng-antibiotic-resistance · Detailed analysis

**Sentence:** Nigeria monitors AMR using a One Health framework overseen by the NCDC.

**Quotes:**

> [8] (ghsindex.org) In October 2024, the Nigeria Centre for Disease Control and Prevention (NCDC) introduced the One Health Antimicrobial Resistance National Action Plan 2.0 2024 – 2028, which lays down strategies to improve surveillance and detection capabilities of AMR.

> [9] (ghsindex.org) Nigeria has set up a comprehensive AMR surveillance system in environmental health sector, which is supported by national reference and sentinel laboratories.

label: supported
note:

---

## p13 · ng-antimalarial-resistance · Executive summary

**Sentence:** Artemisinin-based Combination Therapies (ACTs) maintain high clinical efficacy across Nigeria, achieving up to 100% PCR-corrected Adequate Clinical and Parasitological Response (ACPR) in clinical trials alongside rapid parasite clearance.

**Quotes:**

> [2] (journals.plos.org) Mean PCT was 2.1 ± 0.6 days (95%CI: 1.97–2.24) while PRRD2 was 4815 with 100% adequate clinical and parasitological response.

> [3] (pubmed.ncbi.nlm.nih.gov) After PCR correction, no suspected LPF case was detected and ACPR 67/67 (100%) was achieved in all the individuals. Moreover, a high prevalence of wild-type alleles for mdr1 N86Y (93.7%), and mdr1 D1246Y (87.5%) was observed.

> [4] (media.malariaworld.org) After PCR correction, no suspected LPF case was detected and ACPR 67/67 (100%) was achieved in all the individuals.

label: supported
note:

---

## p14 · ng-counterfeit-medicine-detection · Conflicting evidence and limitations

**Sentence:** **MAS Failure Rates:** The evidence documents SMS performance failures via investigative sampling, but lacks comprehensive statistical uptime data across all five MAS providers nationwide.

**Quotes:**

> [9] (thewhistler.ng) THE WHISTLER experimented with four drugs and with the three drugs, only one got a response which came over 20 minutes later... While response for the first two drugs left unanswered, the third was responded to after 26 minutes.

label: partial
note:

---

## p15 · ng-epharmacy-regulation · Detailed analysis

**Sentence:** Prescription-only medicines sold online are required to be dispensed according to good pharmacy practice.

**Quotes:**

> [3] (nigeriahealthwatch.com) The regulations also prohibit the sale of controlled medications such as narcotics, while prescription-only medicines shall be dispensed based on good pharmacy practice.

label: supported
note:

---

## p16 · ng-llm-local-languages · Conflicting evidence and limitations

**Sentence:** **Missing language coverage**: Performance data for N-ATLaS-LLM covers Igbo, Hausa, and Yoruba, but omits Nigerian Pidgin entirely.

**Quotes:**

> [1] (hf.co) | Accuracy | 4.23/5.0 | 3.72/5.0 | 3.13/5.0 | 3.92/5.0 |

label: unsupported
note: The quote doesn't mention the languages, just numbers

---

## p17 · ng-pharmacogenomics-efavirenz · Detailed analysis

**Sentence:** In Nigerian HIV patients, CYP2B6 genetic variants strongly determine drug exposure.

**Quotes:**

> [2] (pmc.ncbi.nlm.nih.gov) Similarly, 516G>T ( P < 0.001) and 983T>C ( P = 0.009) were significantly associated with plasma EFV concentration.

> [3] (pmc.ncbi.nlm.nih.gov) This study demonstrated approximately three-fold and two-fold higher EFV plasma and hair concentrations, respectively, among CYP2B6 516TT compared with 516GG.

label: unsupported
note:

---

## p18 · ng-pharmacovigilance · Detailed analysis

**Sentence:** 3. **Legal and Operational Guidelines:** Data collection, management, and individual safety report submissions by NAFDAC and marketing authorization holders are legally mandated under Section 11 of NAFDAC's Good Pharmacovigilance Practice Regulation and GVP Guidelines.

**Quotes:**

> [3] (nafdac.gov.ng) This chapter of the GVP guides the implementation of the legal requirements outlined in the Good Pharmacovigilance Practice Regulation, Section 11, specifically for marketing authorization holders and NAFDAC regarding the collection, data management, and submission of individual reports of suspected adverse reactions

label: supported
note:

---

## p19 · ng-sickle-cell-poc-tests · Detailed analysis

**Sentence:** Additionally, performance and feasibility vary significantly across available POC technologies:

**Quotes:**

> [6] (pmc.ncbi.nlm.nih.gov) For example, although the Sickledex10 can indicate the absence or presence of HbS, it cannot differentiate SCD from sickle cell trait. It also gives unreliable results in the newborn. Another variant of the Sickledex method that uses the differential diffusion of the various hemoglobin genotypes requires other expensive accessories to function optimally and may not be able to clearly differentiate the diffusion patterns of some Hb variants.11 Similarly, SickleSCAN12 has been associated with inconsistent visualization of HbA while the recently-developed HemeChip requires continuous electricity supply and huge financial cost to function.13

label: unsupported
note:

---

## p20 · ng-tb-ai-screening · Detailed analysis

**Sentence:** At initial roll-out, the CAD abnormality threshold score was set at 50.

**Quotes:**

> [1] (frontiersin.org) Tuberculosis screening activities using the UPDX with CAD are guided using a parallel screening algorithm where all clients undergo both symptom and CXR screening. The CAD threshold score was set at 50 at roll-out based on a review of available data at the time (). Any client that screened positive for either the symptom or CXR CAD screening was classified as presumptive for TB. Further evaluation was conducted on the presumptive cases by collecting sputum samples for bacteriological tests using any of the molecular WHO-recommended rapid diagnostic tests (mWRDs).

label: supported
note:
