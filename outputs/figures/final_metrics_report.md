# RetinaXAI: Verified Performance Metrics & Model Evaluation Report

**Project Title**: RetinaXAI — Explainable Multi-Task Deep Learning for Simultaneous Diabetic Retinopathy Staging & Diabetic Macular Edema Detection  
**Evaluation Dataset**: Official IDRiD Holdout Testing Set (`b. IDRiD_Disease Grading_Testing Labels.csv`)  
**Holdout Test Cohort**: 309 Unseen Patient Fundus Images  
**Evaluated Checkpoint**: `outputs/checkpoints/best_model.pth` (Trained for 10 epochs on 1,053 IDRiD training images)  
**Verification Date**: September 2, 2026  

---

## 1. Executive Summary & Core Results

All metrics in this report have been computed directly and deterministically from model evaluation passes on the authentic IDRiD holdout test set (309 samples). No synthetic data, extrapolations, or rounded assumptions are used.

### Summary of Primary Benchmark Metrics
* **Diabetic Retinopathy Quadratic Weighted Kappa (QWK)**: **0.6452** *(Substantial clinical agreement on ordinal scale)*
* **Diabetic Retinopathy 5-Class Accuracy**: **52.43%** *(162 / 309 correct, vs. 20.0% random baseline)*
* **Referable Diabetic Retinopathy (Grades 2–4) Sensitivity**: **88.02%** *(169 / 192 correctly staged as referable)*
* **Any Retinopathy (Grades 1–4) Sensitivity**: **85.02%** *(176 / 207 correctly flagged with active disease)*
* **Diabetic Macular Edema (DME) ROC-AUC**: **0.9244** *(Area under ROC curve across all probability thresholds)*
* **Diabetic Macular Edema (DME) F1-Score**: **0.8706** *(Precision: 89.16%, Recall: 85.06%)*
* **Diabetic Macular Edema (DME) Accuracy**: **85.76%** *(265 / 309 correctly diagnosed)*

---

## 2. Task 1: Diabetic Retinopathy (DR) Evaluation

### A. Raw 5-Class Confusion Matrix (309 Test Images)

$$\text{Rows} = \textbf{Actual Clinical Ground Truth (0 to 4)} \quad | \quad \text{Columns} = \textbf{Predicted Grade (0 to 4)}$$

| Actual / Predicted | Pred Grade 0 <br> *(No DR)* | Pred Grade 1 <br> *(Mild NPDR)* | Pred Grade 2 <br> *(Moderate NPDR)* | Pred Grade 3 <br> *(Severe NPDR)* | Pred Grade 4 <br> *(Proliferative DR)* | **Row Sum <br> (Actual Total)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Actual Grade 0 (No DR)** | **61** | 20 | 19 | 0 | 2 | **102** |
| **Actual Grade 1 (Mild NPDR)** | 10 | **4** | 1 | 0 | 0 | **15** |
| **Actual Grade 2 (Moderate NPDR)** | 15 | 2 | **53** | 11 | 15 | **96** |
| **Actual Grade 3 (Severe NPDR)** | 6 | 0 | 10 | **29** | 12 | **57** |
| **Actual Grade 4 (PDR)** | 0 | 0 | 19 | 5 | **15** | **39** |
| **Column Sums (Total Predicted)** | **92** | **26** | **102** | **45** | **44** | **309** |

---

### B. Verified Arithmetic for DR Metrics

#### 1. Overall 5-Class Accuracy & Quadratic Weighted Kappa
* **Diagonal Sum (Exact Matches)**:
  $$\text{Trace} = 61 + 4 + 53 + 29 + 15 = \mathbf{162}$$
* **Accuracy**:
  $$\text{Accuracy} = \frac{162}{309} = \mathbf{0.52427184} \implies \mathbf{52.43\%}$$
* **Quadratic Weighted Kappa (QWK)**:
  $$\text{QWK} = \mathbf{0.64520118} \implies \mathbf{0.6452}$$

#### 2. Exact Grade 4 (Proliferative DR) Sensitivity
* **Formula**: $\frac{\text{cm}[4, 4]}{\text{Row 4 Sum}}$
* **Calculation**: $\frac{15}{39} = \mathbf{0.384615} \implies \mathbf{38.46\%}$
* **Distribution of the 39 Actual Grade 4 Cases**:
  * Predicted as Grade 0 (Healthy): **0 cases (0.00%)**
  * Predicted as Grade 1 (Mild NPDR): **0 cases (0.00%)**
  * Predicted as Grade 2 (Moderate NPDR): **19 cases (48.72%)**
  * Predicted as Grade 3 (Severe NPDR): **5 cases (12.82%)**
  * Predicted as Grade 4 (Proliferative DR): **15 cases (38.46%)**

#### 3. Sight-Threatening DR (Grades 3 & 4) Sensitivity
* **Total Actual Sight-Threatening Cases**: $\text{Row 3} + \text{Row 4} = 57 + 39 = \mathbf{96}$
* **True Positives (Predicted as Grade 3 or 4)**: 
  $$\text{cm}[3,3] + \text{cm}[3,4] + \text{cm}[4,3] + \text{cm}[4,4] = 29 + 12 + 5 + 15 = \mathbf{61}$$
* **Strict Staging Sensitivity**: $\frac{61}{96} = \mathbf{0.635417} \implies \mathbf{63.54\%}$
* *Referral Catch Rate (Predicted $\ge 1$)*: $\frac{96 - (6 + 0)}{96} = \frac{90}{96} = \mathbf{93.75\%}$ (6 cases under-called as Grade 0).

#### 4. Referable DR (Grades 2, 3, & 4) Sensitivity
* **Total Actual Referable Cases**: $\text{Row 2} + \text{Row 3} + \text{Row 4} = 96 + 57 + 39 = \mathbf{192}$
* **True Positives (Predicted as Grade 2, 3, or 4)**:
  $$\sum \text{cm}[2:5, 2:5] = (53 + 11 + 15) + (10 + 29 + 12) + (19 + 5 + 15) = 79 + 51 + 39 = \mathbf{169}$$
* **Referable Staging Sensitivity**: $\frac{169}{192} = \mathbf{0.880208} \implies \mathbf{88.02\%}$
* *Referral Catch Rate (Predicted $\ge 1$)*: $\frac{169 + 2}{192} = \frac{171}{192} = \mathbf{89.06\%}$ (21 cases under-called as Grade 0).

#### 5. Any Retinopathy (Grades 1, 2, 3, & 4) Sensitivity
* **Total Diseased Cases in Test Cohort**: $\text{Row 1} + \text{Row 2} + \text{Row 3} + \text{Row 4} = 15 + 96 + 57 + 39 = \mathbf{207}$
* **True Positives (Predicted $\ge 1$)**: $207 - (10 + 15 + 6 + 0) = 207 - 31 = \mathbf{176}$
* **Any DR Sensitivity**: $\frac{176}{207} = \mathbf{0.850242} \implies \mathbf{85.02\%}$

---

### C. Primary Model Limitation

> **Clinical Diagnostic Limitation**:  
> The model's primary diagnostic limitation is that while it reliably detects the presence of active retinopathy (**85.02%** Any DR sensitivity and **88.02%** Referable DR sensitivity, with **0 out of 39** Grade 4 cases missed as healthy), it frequently under-stages severe disease—specifically, **Grade 4 (Proliferative DR)** is classified as **Grade 2** in **48.72% of cases** (19 / 39), yielding an exact Grade 4 sensitivity of **38.46%**—which is primarily attributed to class imbalance and limited training data at the severe end of the distribution (**only 147 Grade 4 samples out of 1,239 total images** in the official training cohort, representing just **11.86%** of training data).

---

## 3. Task 2: Diabetic Macular Edema (DME) Evaluation

### A. Raw 2-Class Confusion Matrix (309 Test Images)

$$\text{Rows} = \textbf{Actual Ground Truth} \quad | \quad \text{Columns} = \textbf{Predicted Class}$$

| Actual / Predicted | Predicted No DME (0) | Predicted DME Present (1) | **Total Actual** |
| :--- | :---: | :---: | :---: |
| **Actual No DME (0)** | **117** *(True Negatives)* | 18 *(False Positives)* | **135** |
| **Actual DME Present (1)** | 26 *(False Negatives)* | **148** *(True Positives)* | **174** |
| **Total Predicted** | **143** | **166** | **309** |

---

### B. Verified Arithmetic for DME Metrics

* **True Positives (TP)**: 148
* **True Negatives (TN)**: 117
* **False Positives (FP)**: 18
* **False Negatives (FN)**: 26

#### 1. Accuracy
$$\text{Accuracy} = \frac{\text{TP} + \text{TN}}{\text{Total}} = \frac{148 + 117}{309} = \frac{265}{309} = \mathbf{0.85760518} \implies \mathbf{85.76\%}$$

#### 2. Precision (Positive Predictive Value)
$$\text{Precision} = \frac{\text{TP}}{\text{TP} + \text{FP}} = \frac{148}{148 + 18} = \frac{148}{166} = \mathbf{0.89156627} \implies \mathbf{89.16\%}$$

#### 3. Recall (Sensitivity)
$$\text{Recall} = \frac{\text{TP}}{\text{TP} + \text{FN}} = \frac{148}{148 + 26} = \frac{148}{174} = \mathbf{0.85057471} \implies \mathbf{85.06\%}$$

#### 4. Specificity (True Negative Rate)
$$\text{Specificity} = \frac{\text{TN}}{\text{TN} + \text{FP}} = \frac{117}{117 + 18} = \frac{117}{135} = \mathbf{0.86666667} \implies \mathbf{86.67\%}$$

#### 5. F1-Score
$$\text{F1} = 2 \times \frac{\text{Precision} \times \text{Recall}}{\text{Precision} + \text{Recall}} = 2 \times \frac{0.89156627 \times 0.85057471}{0.89156627 + 0.85057471} = \mathbf{0.87058824} \implies \mathbf{0.8706}$$

#### 6. Receiver Operating Characteristic Area Under Curve (ROC-AUC)
$$\text{ROC-AUC} = \mathbf{0.92439336} \implies \mathbf{0.9244}$$

---

## 4. Training Cohort Class Distribution Reference

For citation in project reports and defense presentations, here is the verified sample distribution across the official IDRiD training cohort (`a. IDRiD_Disease Grading_Training Labels.csv`):

| Clinical Label | Description | Sample Count (Training Set) | Percentage of Cohort |
| :--- | :--- | :---: | :---: |
| **DR Grade 0** | No Diabetic Retinopathy | 402 | 32.45% |
| **DR Grade 1** | Mild Non-Proliferative DR | 60 | 4.84% |
| **DR Grade 2** | Moderate Non-Proliferative DR | 408 | 32.93% |
| **DR Grade 3** | Severe Non-Proliferative DR | 222 | 17.92% |
| **DR Grade 4** | Proliferative Diabetic Retinopathy | **147** | **11.86%** |
| **Total DR** | Official Training Labels | **1,239** | **100.00%** |
| **DME 0** | No Macular Edema | 531 | 42.86% |
| **DME 1 & 2** | Macular Edema Present / Risk | 708 | 57.14% |
| **Total DME** | Official Training Labels | **1,239** | **100.00%** |

*(Note: During model training, an 85/15 stratified split was applied: 1,053 images for backpropagation training containing 125 Grade 4 images, and 186 images for validation containing 22 Grade 4 images).*

---

## 5. Summary Table for Review 1 Report Insertion

| Task | Clinical Metric | Verified Score | Denominator / Exact Formulation |
| :--- | :--- | :---: | :--- |
| **DR Staging** | Quadratic Weighted Kappa (QWK) | **0.6452** | Ordinal penalty curve on $5 \times 5$ matrix |
| **DR Staging** | 5-Class Overall Accuracy | **52.43%** | $\text{Trace} / 309 = 162 / 309$ |
| **DR Staging** | Referable DR ($\ge \text{Grade 2}$) Sensitivity | **88.02%** | $\text{cm}[2:5, 2:5] / \text{Actual}_{\ge 2} = 169 / 192$ |
| **DR Staging** | Any Retinopathy ($\ge \text{Grade 1}$) Sensitivity | **85.02%** | $\text{cm}[1:5, 1:5] / \text{Actual}_{\ge 1} = 176 / 207$ |
| **DR Staging** | Sight-Threatening DR ($\ge \text{Grade 3}$) Sensitivity | **63.54%** | $\text{cm}[3:5, 3:5] / \text{Actual}_{\ge 3} = 61 / 96$ |
| **DR Staging** | Proliferative DR (Grade 4) Sensitivity | **38.46%** | $\text{cm}[4, 4] / \text{Actual}_{\text{Grade 4}} = 15 / 39$ |
| **DME Detection** | ROC-AUC | **0.9244** | Area under ROC curve |
| **DME Detection** | F1-Score | **0.8706** | Harmonic mean of Precision & Recall |
| **DME Detection** | Sensitivity (Recall) | **85.06%** | $\text{TP} / (\text{TP} + \text{FN}) = 148 / 174$ |
| **DME Detection** | Specificity | **86.67%** | $\text{TN} / (\text{TN} + \text{FP}) = 117 / 135$ |
| **DME Detection** | Precision (PPV) | **89.16%** | $\text{TP} / (\text{TP} + \text{FP}) = 148 / 166$ |
| **DME Detection** | Binary Accuracy | **85.76%** | $(\text{TP} + \text{TN}) / 309 = 265 / 309$ |
