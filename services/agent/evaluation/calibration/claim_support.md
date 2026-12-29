# Claim support: hand labels

20 sentences picked at random from `2026-12-28-report-gemini-3.6-flash.jsonl`.

After `label:` write **supported**, **partial** or **unsupported** (or s / p / u).
Judge only from the quotes shown, not from what you know about the topic.

- **supported**: everything the sentence says is in the quotes, or follows directly from them.
- **partial**: the main point is there, but the sentence adds something: a number, a stronger word,
  a wider scope, a cause or a detail.
- **unsupported**: the quotes don't back the main point, or contradict it.

`note:` is optional: a few words on why, useful when you disagree with the judge later.

---

## p01 · ng-ai-health-regulation · Detailed analysis

**Sentence:** Despite the absence of a unified statutory regulation, Nigeria has established broader strategy frameworks that prioritize healthcare AI and digital health transformation:

**Quotes:**

> [1] (journals.ezenwaohaetorc.org) Currently, no single statutory body exercises comprehensive jurisdiction over AI health technologies in Nigeria. Instead, oversight is fragmented across various principal regulatory authorities that include: the National Agency for Food and Drug Administration and Control (NAFDAC)... the Medical and Dental Council of Nigeria (MDCN)... and the Nigerian Communications Commission (NCC)...

> [2] (independent.ng) He said Nigeria had established policy frameworks to support digital health transformation, including the Nigeria Digital Health Strategy 2021–2025, the Nigeria Digital-in-Health Initiative and the National Digital Health Architecture... According to him, the National Artificial Intelligence Strategy, launched in September 2025, also identifies healthcare as a priority sector for AI adoption.

label: supported
note:

---

## p02 · ng-antibiotic-resistance · Key findings

**Sentence:** Nigeria launched its One Health Antimicrobial Resistance National Action Plan 2.0 (NAP 2.0, 2024–2028) to strengthen multi-sectoral surveillance across human, animal, and environmental sectors.

**Quotes:**

> [8] (ghsindex.org) In October 2024, the Nigeria Centre for Disease Control and Prevention (NCDC) introduced the One Health Antimicrobial Resistance National Action Plan 2.0 2024 – 2028, which lays down strategies to improve surveillance and detection capabilities of AMR.

> [9] (ghsindex.org) Nigeria has set up a comprehensive AMR surveillance system in environmental health sector, which is supported by national reference and sentinel laboratories.

label: partial
note:

---

## p03 · ng-antimalarial-resistance · Detailed analysis

**Sentence:** In response to antimalarial resistance risks, global guidance—including the WHO World Malaria Report 2025 and the WHO 2024 implementation guide—urges Nigerian policymakers to diversify treatment pressure.

**Quotes:**

> [8] (pmc.ncbi.nlm.nih.gov) The policy implications for Nigeria are specific and time-sensitive. The WHO’s 2024 implementation guide on multiple first-line therapies provides a framework to diversify treatment pressure... Although the use of multiple first-line ACTs is not entirely novel in the Nigerian context, Nigeria’s national malaria strategic framework would benefit from strengthening and formalising this practice

label: unsupported
note:

---

## p04 · ng-counterfeit-medicine-detection · Executive summary

**Sentence:** While handheld spectrometers have demonstrated field effectiveness by contributing to a statistically significant drop in failed anti-malarials in Lagos, consumer verification via MAS suffers from operational hurdles, including delayed or missing SMS responses caused by telecom network issues.

**Quotes:**

> [8] (aei.org) we analyze anti-malarial drug samples procured randomly from pharmacies in the largest city in Nigeria, the port of Lagos prior to and after the spectrometers were deployed. There is a statistically significant drop in the number of drugs failing quality control tests after the spectrometers were introduced

> [9] (thewhistler.ng) THE WHISTLER experimented with four drugs and with the three drugs, only one got a response which came over 20 minutes later... While response for the first two drugs left unanswered, the third was responded to after 26 minutes.

> [10] (thewhistler.ng) “If there is any delay, it would be due to network and that is why there is a number on that sachet where you have the scratch and text, the number to text, there is a number to call in case of any delay."

label: supported
note: I don't know where the model got via MAS from

---

## p05 · ng-epharmacy-regulation · Executive summary

**Sentence:** Oversight is heavily constrained by gaps in regulating electronic aggregators, limited guidance on digital prescribing, vendor anonymity, and significant resource and technical limitations among regulatory authorities.

**Quotes:**

> [7] (streamlinefeed.co.ke) Unlike physical pharmacies, online vendors can operate anonymously, change domains rapidly, and ship products across state lines, making traditional inspection methods largely ineffective.

> [8] (businessday.ng) In practice, however, the 2021 framework left material gaps. It did not adequately address electronic pharmacy aggregators, it retained a rigid approach to physical premises, it provided limited guidance on digital prescribing and dispensing

> [9] (nigeriahealthwatch.com) Unfortunately, today’s regulators are often stretched thin as most of them lack the know-how and or resources to effectively carry out their duties.

label: supported
note: The text were heavily changed

---

## p06 · ng-llm-local-languages · Conflicting evidence and limitations

**Sentence:** **General vs. medical domain scope**: Benchmark frameworks such as AfroBench and IrokoBench cover general natural language processing tasks, reasoning, and knowledge, but the evidence does not establish whether they contain health-specific query evaluations.

**Quotes:**

> [2] (huggingface.co) AfroBench (Ojo et al., 2023) is a comprehensive evaluation framework covering 64 African languages, 15 tasks, and 22 datasets. It provides a rigorous, standardized way to measure LLM performance across the linguistic diversity of the continent.

> [5] (francisokafor.com) It has three tasks: AfriXNLI for natural language inference, AfriMGSM for mathematical reasoning and AfriMMLU for multiple-choice knowledge.

label: partial
note: IrokoBench wasn't mentioned

---

## p07 · ng-pharmacogenomics-efavirenz · Key findings

**Sentence:** **Elevated drug exposure**: Homozygous 516TT individuals exhibit approximately three-fold higher efavirenz plasma concentrations and two-fold higher hair concentrations compared to 516GG individuals.

**Quotes:**

> [3] (pmc.ncbi.nlm.nih.gov) This study demonstrated approximately three-fold and two-fold higher EFV plasma and hair concentrations, respectively, among CYP2B6 516TT compared with 516GG.

label: supported
note:

---

## p08 · ng-pharmacovigilance · Detailed analysis

**Sentence:** **Educational Knowledge Deficits:** Academic evaluation of medical, pharmacy, and nursing undergraduates in South-West Nigeria shows that overall student knowledge regarding ADRs and pharmacovigilance reporting is poor, with program-specific educational gaps identified across all three fields.

**Quotes:**

> [7] (bumj.babcock.edu.ng) Though the knowledge of Nigerian undergraduate medical, pharmacy and nursing students about adverse drug reactions and their’ reporting was generally poor, this study identified gaps peculiar to each of the three programmes.

label: partial
note: The text citation didn't hold the full details like the text holds

---

## p09 · ng-sickle-cell-poc-tests · Detailed analysis

**Sentence:** To reinforce this policy, the government updated the National Guidelines for the Prevention, Control and Management of Sickle Cell Disease and established six regional Centres of Excellence (one in each geopolitical zone) equipped with HPLC machines to handle newborn screening, specialized diagnosis, and care.

**Quotes:**

> [4] (von.gov.ng) He also announced the revision of the National Guidelines for the Prevention, Control and Management of Sickle Cell Disease to strengthen the use of Hydroxyurea therapy and other evidence-based interventions. ... He said the government had established and equipped six Centres of Excellence for Sickle Cell Disease, one in each geopolitical zone. “These centres are fitted with High-Performance Liquid Chromatography machines and other critical resources to support newborn screening, specialised diagnosis and comprehensive care,” he said.

label: supported
note:

---

## p10 · ng-tb-ai-screening · Executive summary

**Sentence:** However, widespread scale-up is hindered by slow institutional adoption by the National Tuberculosis and Leprosy Control Programme (NTBLCP), operational trade-offs in threshold score selection, lack of electricity requiring off-grid hardware, and regional security challenges.

**Quotes:**

> [4] (scirp.org) There is an inherent trade-off in the selection of the threshold score; a lower threshold score will maximize sensitivity of the tool to detect true TB cases among the population being screened but will incur additional costs related to unnecessary follow-on diagnostic testing due to reduced specificity. On the other hand, a higher threshold score will reduce the volume, and thus costs, of follow-on diagnostic testing and will likely identify more severe cases, but its reduced sensitivity will result in missed cases.

> [5] (scirp.org) Uptake of this technology has been shown to have the greatest yield in TB diagnosis; however, the use has been slow within the NTBLCP. Presently only 12 units are in operation for TB case finding across nine states in the Nigeria despite demonstrated high yield in the KNCV pilot intervention in selected hard-to-reach locations in Nigeria.

> [6] (link.springer.com) We used a MinXray Impact system interpreted by AI (qXR V3), which is a wireless setup and can be run without electricity. [...] In northeast Nigeria, poverty, political instability and corruption, and domestic terrorism from Boko Haram all lead to weak public health infrastructure and poor access to care.

label: supported
note:

---

## p11 · ng-ai-health-regulation · Conclusions

**Sentence:** Readers can have moderate confidence regarding the fragmented regulatory oversight structure and the existence of national digital strategies, as these are directly supported by verified quotes.

**Quotes:**

> [1] (journals.ezenwaohaetorc.org) Currently, no single statutory body exercises comprehensive jurisdiction over AI health technologies in Nigeria. Instead, oversight is fragmented across various principal regulatory authorities that include: the National Agency for Food and Drug Administration and Control (NAFDAC)... the Medical and Dental Council of Nigeria (MDCN)... and the Nigerian Communications Commission (NCC)...

> [2] (independent.ng) He said Nigeria had established policy frameworks to support digital health transformation, including the Nigeria Digital Health Strategy 2021–2025, the Nigeria Digital-in-Health Initiative and the National Digital Health Architecture... According to him, the National Artificial Intelligence Strategy, launched in September 2025, also identifies healthcare as a priority sector for AI adoption.

label: supported
note:

---

## p12 · ng-antibiotic-resistance · Detailed analysis

**Sentence:** In Benin City, 64.22% of participants acquired antibiotics without a prescription, with pharmacists recommending antibiotics more frequently than doctors (44.11% vs. 24.44%) and serving as the primary source of antibiotics for 62.89% of respondents.

**Quotes:**

> [15] (ajhse.org) More than half [289 (64.22%)] of the participants sometimes got antibiotics without prescription. More Pharmacists recommended antibiotics for participants compared to doctors (44.11%: 24.44%), while more than half of the study population (62.89%) got their antibiotics from pharmacies.

label: Partial
note: No mention of Benin city in the citation

---

## p13 · ng-antimalarial-resistance · Executive summary

**Sentence:** However, non-canonical mutations outside the β-propeller domain (such as _Pfkelch13_ N-terminal mutations K189T and R255K) are present and correlate significantly with prolonged parasite clearance times.

**Quotes:**

> [5] (journals.plos.org) However, four distinct mutations, K189T (64.2%), K189N (1.9%), R255K (3.8%), and N217H (1.9%) were identified within the N-terminal domain of the prospective samples... The K189T and R255K mutations correlated significantly with longer parasite clearance time in treated patients (P < 0.002).

> [6] (pmc.ncbi.nlm.nih.gov) identified N-terminal domain mutations, specifically K189T and R255K, whose frequencies correlated significantly with prolonged parasite clearance times in treated patients, suggesting that non-canonical molecular pathways may contribute to reduced artemisinin susceptibility in Nigerian parasite populations [ 4 ]. These observations underscore the limitation of relying solely on validated beta-propeller markers

label: supported
note:

---

## p14 · ng-counterfeit-medicine-detection · Key findings

**Sentence:** **Outdated Official Baseline Data:** NAFDAC's formal baseline prevalence figure of 16.7% dates back approximately 14 years.

**Quotes:**

> [3] (nafdac.gov.ng) One of our strategic plans is to reduce substandard and falsified medicines to not more than 5% prevalence in Nigeria by year 2025. Globally, the prevalence is about 10%. The last data we have on prevalence of SFs in Nigeria is 16.7% but that was about 14 years ago.

> [4] (nafdac.gov.ng) The last data we have on prevalence of SFs in Nigeria is 16.7% but that was about 14 years ago. Thus, it is high time we did the survey on the prevalence.

label: supported
note:

---

## p15 · ng-epharmacy-regulation · Conflicting evidence and limitations

**Sentence:** All sources consistently outline the PCN's statutory role, report identical medicine safety hazards, and cite similar enforcement and structural deficiencies.

**Quotes:**

> [1] (medicalworldnigeria.com) The Pharmacists Council of Nigeria (PCN) in exercise of powers conferred upon it by PCN ACT P17 LFN 2004 made regulations on Online Pharmacy Practice in Nigeria (Online Pharmacy Regulations 2021) which was gazetted by the Federal Government in July 2021

> [5] (streamlinefeed.co.ke) However, this digital transformation has outpaced regulatory frameworks, creating a fertile ground for the sale of unverified, substandard, and outright counterfeit medicines.

> [8] (businessday.ng) In practice, however, the 2021 framework left material gaps. It did not adequately address electronic pharmacy aggregators, it retained a rigid approach to physical premises, it provided limited guidance on digital prescribing and dispensing

> [9] (nigeriahealthwatch.com) Unfortunately, today’s regulators are often stretched thin as most of them lack the know-how and or resources to effectively carry out their duties.

label: supported
note:

---

## p16 · ng-llm-local-languages · Detailed analysis

**Sentence:** **IrokoBench**: A peer-reviewed benchmark published at NAACL 2025 by Masakhane and collaborators.

**Quotes:**

> [4] (francisokafor.com) IrokoBench, published at NAACL 2025 by Masakhane and collaborators, is a human-translated benchmark for 17 typologically diverse African languages including Yoruba, Hausa and Igbo.

label: supported
note:

---

## p17 · ng-pharmacogenomics-efavirenz · Executive summary

**Sentence:** Interestingly, higher plasma efavirenz levels and the 983T>C variant were associated with improved neurocognitive performance in an evaluated Nigerian cohort.

**Quotes:**

> [5] (pmc.ncbi.nlm.nih.gov) total neurocognitive performance was significantly associated with plasma EFV concentrations ( r = 0.23, P = 0.043) and 983T>C genotype ( r = 0.38, P < 0.0005).

label: supported
note:

---

## p18 · ng-pharmacovigilance · Key findings

**Sentence:** **Multi-Channel Data Collection:** NAFDAC collects ADR reports via paper-based NAFDAC Yellow Forms (triplicate hard copies), website e-reporting, PRASCOR, and the mobile Med Safety app.

**Quotes:**

> [1] (nafdac.gov.ng) The National Pharmacovigilance Centre (NPC) within NAFDAC coordinates pharmacovigilance activities in Nigeria. Over the years, NPC has used hard copy ADR triplicate forms (NAFDAC Yellow Forms), e-reporting on the NAFDAC website, and PRASCOR to collect ADR reports.

> [2] (nafdac.gov.ng) To address the underreporting challenge, NAFDAC directs the widespread adoption of the Med Safety App—a mobile application that is free to download on Android and iOS devices.
> Key features include:
> • Offline report creation with automatic submission upon internet reconnection.
> • Direct linkage to the WHO’s VigiFlow database, eliminating the need for manual entry.

label: supported
note:

---

## p19 · ng-sickle-cell-poc-tests · Executive summary

**Sentence:** Implementation readiness is supported by Nigeria's Universal Newborn Screening Policy, updated national management guidelines, and six regional Centres of Excellence fitted with HPLC machines.

**Quotes:**

> [3] (von.gov.ng) The Federal Government has announced the initiation for the implementation of the Universal Newborn Screening Policy for Sickle Cell Disease (SCD) at select healthcare facilities within Lagos, Kano, and the Federal Capital Territory (FCT). ... programme was being implemented with support from the Clinton Health Access Initiative (CHAI).

> [4] (von.gov.ng) He also announced the revision of the National Guidelines for the Prevention, Control and Management of Sickle Cell Disease to strengthen the use of Hydroxyurea therapy and other evidence-based interventions. ... He said the government had established and equipped six Centres of Excellence for Sickle Cell Disease, one in each geopolitical zone. “These centres are fitted with High-Performance Liquid Chromatography machines and other critical resources to support newborn screening, specialised diagnosis and comprehensive care,” he said.

label: supported
note:

---

## p20 · ng-tb-ai-screening · Conclusions

**Sentence:** However, broader impact remains constrained by institutional scale-up delays, infrastructure deficits, regional security threats, and the operational challenge of balancing sensitivity against diagnostic testing costs when configuring AI thresholds.

**Quotes:**

> [4] (scirp.org) There is an inherent trade-off in the selection of the threshold score; a lower threshold score will maximize sensitivity of the tool to detect true TB cases among the population being screened but will incur additional costs related to unnecessary follow-on diagnostic testing due to reduced specificity. On the other hand, a higher threshold score will reduce the volume, and thus costs, of follow-on diagnostic testing and will likely identify more severe cases, but its reduced sensitivity will result in missed cases.

> [5] (scirp.org) Uptake of this technology has been shown to have the greatest yield in TB diagnosis; however, the use has been slow within the NTBLCP. Presently only 12 units are in operation for TB case finding across nine states in the Nigeria despite demonstrated high yield in the KNCV pilot intervention in selected hard-to-reach locations in Nigeria.

> [6] (link.springer.com) We used a MinXray Impact system interpreted by AI (qXR V3), which is a wireless setup and can be run without electricity. [...] In northeast Nigeria, poverty, political instability and corruption, and domestic terrorism from Boko Haram all lead to weak public health infrastructure and poor access to care.

label: supported
note:
