# Continue Session: Whats the owasp top 10 

- **Saved At:** 2026-12-21 14:39:15
- **Session ID:** `b817f838-bf53-4771-b50b-31395b0438e5`

---

### User

Whats the owasp top 10 

---

### Assistant ()



---

### User

whats the owasp top 10

---

### Assistant ()

The **OWASP Top 10** is a publicly available list of critical web security risks published by the Open Web Application Security Project (OWASP). It represents a consensus of research findings and industry experience regarding web application security vulnerabilities that are most prevalent or dangerous.

While the specific wording changes slightly between editions (v2, v3, and v4), the core categories remain similar. Here is the list based on **OWASP Top 10 (2021)**, which is the current standard:

### OWASP Top 10 (2021)

1.  **Broken Access Control**
    *   Also known as IDOR (Insecure Direct Object References).
    *   **Issue:** Applications often fail to restrict access based on identity and authentication, or they don't enforce proper authorization checks. This allows attackers to access resources or actions not intended for them (e.g., viewing another user's profile data).
2.  **Cryptographic Failures**
    *   **Issue:** Sensitive data is transmitted or stored without adequate protection. Examples include sending data over HTTP instead of HTTPS, storing passwords in plain text, or using weak encryption algorithms.
3.  **Injection**
    *   This remains a top risk.
    *   **Issue:** User input is sent to interpreters (SQL parsers, command shells) without proper sanitization/escaping. Common types include SQL Injection, Command Injection, and NoSQL Injection.
4.  **Insecure Design**
    *   Introduced as a new category in v3.2 to elevate from just code to architectural flaws.
    *   **Issue:** Flaws in the security architecture or design phase of software (e.g., lack of data classification, trust boundaries defined too late). It emphasizes that bad security is often planned, not just implemented poorly.
5.  **Security Misconfiguration**
    *

---

