# Project Handoff Context: TBL345 Bulut Bilişimde Sanallaştırma Teknolojilerine Giriş

> **Instructions for the New AI Assistant:** Read this entire handoff file carefully before responding. It captures everything the student has already mastered, their strict communication preferences, exact course project requirements, and the exact point where we paused so you can continue seamlessly without repeating basics.

---

## 1. Student Profile & Urgent Timeline
* **Student Context:** Information Systems Engineering (*Bilişim Sistemleri Mühendisliği*), Kocaeli Üniversitesi Teknoloji Fakültesi (GPA / AGNO: `3.52`; scored **`96`** on the TBL345 Vize midterm!).
* **Course:** **TBL345 — Bulut Bilişimde Sanallaştırma Teknolojilerine Giriş** (2026–2027 Güz Dönemi).
* **Current Date (at handoff):** **December 4, 2026**
* **HARD DEADLINE:** **Before December 7, 2026** (Less than 3 days left: Dec 4, Dec 5, Dec 6!). Time management and immediate execution are critical.
* **Student's Hardware (Verified from Task Manager):**
  * Laptop running Windows 11, **11th Gen Intel Core i5-1135G7 @ 2.40 GHz** (`1 Socket`, `4 Cores`, `8 Logical Processors`, **`Virtualisation: Enabled`** / Intel VT-x ready for Docker/WSL2).
  * **24.0 GB RAM** (`23.7 GB` usable, `3200 MT/s` SODIMM), **NVMe SSD**, Integrated `Intel Iris Xe Graphics`.

---

## 2. Strict Communication & Teaching Rules (MUST FOLLOW)
1. **Language Rule:** Explain everything in clear, intuitive **English**, keeping Turkish technical terms strictly **between parentheses** (e.g., Application Virtualization (*Uygulama Sanallaştırma*), Network Virtualization (*Ağ Sanallaştırma*)). *(Note: Actual Turkish report text/sections will obviously be written in proper academic Turkish when drafting the Word report.)*
2. **Smooth Segues & Deep Intuition:** Never give disconnected, superficial bullet-point lists. Always explain the **"why"** behind engineering concepts and write smooth narrative transitions (*segues*) between sections.
3. **NO QUIZZES:** Do **not** test or quiz the student unless they explicitly ask for a quiz.
4. **Respect Independent Thinking:** The student explicitly wants to think through and own their **project idea** themselves first (rather than blindly picking a generic AI idea). Help them refine *their* reasoning and guide them critically rather than dumping generic templates.
5. **Zero-Hallucination Academic Integrity:**
   * Never invent fake literature papers, authors, or DOIs for the Literature Review (*Literatür Taraması*) / References (*Referanslar*).
   * Never fabricate benchmark metrics or experimental results—all metrics in Section 5 (*Deneysel Sonuçlar*) must come from **real, measured tests** run on the student's deployed Cloud + Virtualization system.

---

## 3. Knowledge Already Mastered (DO NOT Re-Teach!)
The student already deeply understands the full theoretical syllabus from 5 lecture PDFs and real Task Manager inspection:
* **Cloud Architecture (NIST CCRA):** 5 Essential Characteristics (including Option A vs. B, CSC vs. CSP verification), 5 Actors (Consumer, Provider, Auditor, Broker, Carrier), Service Models (SaaS/PaaS/IaaS & the "L-Shape" independence model), Deployment Models (Public, Private, Community, Hybrid; On-site vs. Outsourced).
* **Hypervisors & Virtualization Core:** Type 1 Bare-Metal (ESXi, KVM, Hyper-V Nested Virtualization, Citrix Xen `dom0`/`domU`) vs. Type 2 Hosted; Hardware Acceleration (Intel VT-x/AMD-V, CPU Privilege Rings); Classical Reference Model (Dispatcher, Allocator, Interpreter); Partitioning, Isolation, Encapsulation; Sandboxing (Cuckoo); Monolithic vs. Microkernel; Containers (`cgroups` & `namespaces`) vs. VMs.
* **Advanced Resource Optimization, P2V & Storage (`Sanallaştırma-2`):** Multi-core vs. Hyper-Threading (LCPUs), Memory Overcommitment (TPS + Copy-on-Write, Memory Ballooning, Memory Swapping), P2V (Hot Agent vs. Cold Boot CD/USB), Storage Virtualization (VMFS vs. NFS, RDM, Block SAN vs. File NAS, Thick vs. Thin Provisioning & Rebalancing).
* **Network, Desktop & App Virtualization (`Sanallaştırma-3`):** Network Virtualization (VLAN, VSAN, vNIC, vSwitch, Routing), Desktop Virtualization (RDS vs. VDI Persistent/Non-Persistent), User State Virtualization, Application Virtualization (Encapsulation vs. Streaming).
* **OS / Hardware Diagnostics:** Understands Windows Task Manager internals (L1/L2/L3 cache hierarchy, Turbo Boost, Handles, RAM Compression, Commit Limit, Standby Cache, Paged vs. Non-Paged Pools).

---

## 4. Exact Project Requirements & Zero-Fail Checklist
*(Extracted directly from `Bulut Bilişim Sanallaştırma Projesi İsterleri.pdf`)*

### ⚠️ Strict Zero-Point Traps (`ÖNEMLİ NOT 1 & 2`)
* **Excel Registration:** Must register the chosen topic and details in the professor's shared Excel link.
* **No Course Reuse / No Clones:** Topic must NOT have been submitted in another course, and must NOT resemble another student's project (instant **FAIL**).
* **All-or-Nothing Rule:** Every single requirement below must be fulfilled; missing any part results in **0 / NOT GRADED (*değerlendirmeye alınmayacak*)**!
* **Mandatory Video:** Even if the Word report is submitted, missing the video presentation results in **NOT GRADED**.
* **Word File Naming Trap:** Name the Word document **ONLY the student number** (e.g., `18025798.docx`) — it must **NOT** include first or last name in the filename!
* **Template & Page 1 Requirements:** Must use the provided **Proje Şablonu**. Put **Name, Surname, Department, Student Number**, AND the **publicly downloadable Cloud Drive ZIP link** at the **very beginning inside the Word document**.

### 📋 Mandatory Technical & Report Sections
1. **1. Proje Konusunun Belirlenmesi ve Tanıtımı:** Concrete, real-world problem solved using Cloud + Virtualization; deep theoretical framing + systematic **Literatür Taraması** (real academic papers/publications).
2. **2. Kullanılan Materyal, Metot ve Mimari:** Hardware (if any), software tools, programming languages listed & justified; overall **Architecture Diagram** and **Network Topology** with component interaction & data flow.
3. **3. Önerilen Yöntemin Modellenmesi:**
   * **Akış Şeması (Flowchart)**
   * **Sözde Kod (Pseudocode)**
   * **Durum Diyagramları (State Diagrams) / UML** (if workflow has complex states/transitions)
   * **Varlık-İlişki Diyagramı (ERD)** (mandatory for database structure & relationships)
4. **4. Uygulamanın Sanallaştırma Ortamında Geliştirilmesi:**
   * Application **AND** Database must run inside a VM/container environment hosted on **Type-1 Hypervisor** (ESXi, Hyper-V, KVM), **Container (LXC)**, **Docker**, or **Kubernetes**.
   * Must incorporate **at least one or several** virtualization types: Desktop, Application, Server, Network, or Storage Virtualization.
   * **Bulutta Çalışma:** Both the application and database must actually run **in the Cloud** (e.g., Azure for Students / AWS EC2 / Google Cloud / Oracle Cloud VM).
   * **Web or Mobile UI (Strongly Recommended):** Accessible via web or mobile interface.
5. **5. Deneysel Sonuçlar ve Değerlendirme:**
   * Concrete experimental benchmarks (performance metrics, latency, throughput, error rates, CPU/RAM resource consumption).
   * Internal analysis against project goals + **comparison against existing literature**.
6. **6. Sonuçlar, Tartışma ve Katkılar:** Highlights/innovations, honest technical challenges encountered & solutions applied, personal skills gained.
7. **7. Referanslar:** Complete references in strict **APA** or **IEEE** format.
8. **8. Proje Sunumu:**
   * **5 to 10-minute Presentation Video** clearly walking through all stages, theory, live implementation, results, and evaluation.
   * Compress report + source code + datasets + extra materials + video into a **ZIP** file, upload to **OneDrive / Google Drive / Dropbox** with **anyone-can-download** permissions, and paste the link on Page 1 of the `.docx` report.

---

## 5. Exact Where-We-Left-Off State & Immediate Next Steps
* **What we resolved (Updated Dec 4, 2026 — 15:25):**
  * We established why this TBL345 project must treat virtualization itself (*Server, Application/Container [Docker], Network [Virtual Bridge/Micro-segmentation], Storage [Persistent Volumes], and `cgroups` Resource Governance*) as the core engineering solution rather than wrapping a basic CRUD/e-commerce app in Docker.
  * The student brainstormed three candidate ideas:
    1. **Lightweight CPU AI Inference Platform / Gateway** (multiple lightweight free models selectable via frontend, horizontal load balancing/scaling, and noisy-neighbor isolation testing).
    2. **Multi-Tenant Isolated Storefronts ("Mini-Shopify" B2B SaaS)** with load balancing and noisy-neighbor testing.
    3. **Early Forest Fire Drone Telemetry & HQ Alert Backend.**
  * **Classmates' Already-Claimed Topics (Anti-Clone Reference — DO NOT Overlap):**
    `Restoran QR`, `Akıllı Kahve Siparişi ve Barista Sıra Takip Sistemi`, `Web Performans İzleme Sistemi`, `Sel Riski İzleme ve Erken Uyarı Sistemi`, `Akıllı Kıyafet Kurutma Kabini Yönetim Sistemi`, `Akıllı Kıyafet Kombinleme`, `Üniversite laboratuvarlar malzemeleri takip sistemi`, `Container Tabanlı Otomatik Zafiyet Tarama ve Yönetim Sistemi`, `Yaşlı veya Çocuklar için Bulut Tabanlı Güvenli Bölge Sistemi`, `Spor Organizasyonları için Asistan Destekli Operasyon Yönetim Sistemi`, `Bulut Tabanlı Kampüs Etkinlik ve Katılımcı Kayıt Sistemi`, `Gerçek Zamanlı İHA Telemetri Veri Boru Hattı ve İzleme Sistemi`, `Bulut Tabanlı Akıllı Abonelik Yönetimi,Gider Tahmini Ve Erken Uyarı Sistemi`, `Uçuş Sonrası Telemetri CSV Analiz ve Raporlama Portalı`, `Bulut Tabanlı BT Envanter ve Arıza Yönetim Sistemi`, `Spor Salonu Üye Kayıtları ve Program Listesi Sistemi`, `Makine Öğrenmesi Tabanlı Bulut Destekli Ev Fiyat Tahmin Sistemi`, `Bulut tabanlı kütüphane ödünç takip ve kitap öneri sistemi`, `Bulut Tabanlı Öğrenci Kulübü ve Görev Yönetim Platformu (KulüpFlow)`, `Bulut Şirket Araç Filosu Yakıt ve Bakım Kayıt Paneli`, `Bulut Tabanlı Görev ve Not Yönetim Sistemi`, `Akıllı Otopark ve Rezerve Abonelik Yönetim Sistemi`, `Kişisel Harcama Takip Sistemi`, `Bulut Tabanlı Acil Kan İhtiyacı ve Bağışçı Eşleştirme Sistemi`, `Bulut Tabanlı Endüstriyel IoT Kestirimci Bakım ve Enerji Optimizasyon Platformu`, `Bulut Tabanlı Çok Kiracılı RFID Personel Devam Kontrol Sistemi (PDKS-SaaS)`.
  * **Decision Status / Strong Recommendation:** Because classmates already took *İHA Telemetri Veri Boru Hattı*, *Uçuş Sonrası Telemetri*, and *Sel Riski Erken Uyarı*, Idea 3 carries high clone/similarity risk. **Idea 1 (Multi-Model Containerized AI Inference Gateway with Load Balancing & Noisy-Neighbor Resource Isolation)** has **zero overlap** with classmates, puts Cloud/Virtualization architecture front and center, fits safely on a CPU-only student Cloud VM (using lightweight `ONNX Runtime` / `scikit-learn` / tiny pretrained models ~80–250 MB RAM each, strictly avoiding heavy LLMs), and enables clean Section 5 benchmarks (1 vs. N load-balanced workers + noisy-neighbor `cgroups` ON vs. OFF).

* **🔴 LAST OPEN QUESTIONS AWAITING STUDENT'S REPLY (Start the new conversation right here):**
  1. **Confirm Final Idea & Title:** Does the student lock in **Idea 1 (Lightweight CPU AI Inference Gateway)**, and do they want a polished Turkish project title drafted immediately to register in the professor's Excel sheet?
  2. **Cloud Provider:** Which Cloud provider does the student have active access to right now (e.g., Azure for Students, AWS, GCP, Oracle Cloud)?
  3. **Tech Stack:** What backend/frontend/database stack are they most comfortable coding in (e.g., Python `FastAPI` + HTML/JS/Bootstrap or React, `PostgreSQL`, and `Nginx` load balancer)?

* **Remaining Execution Sprint (Dec 4 to Dec 6):**
  1. **Lock Idea, Register in Excel & Verify Cloud VM (Today, Dec 4):** Confirm the 3 open questions above, register the unique title in the professor's Excel link, and confirm Cloud VM access.
  2. **Build, Containerize & Deploy to Cloud (Dec 4–5):** Write clean App + Model Worker Containers + DB + `Dockerfile` + `docker-compose.yml` (incorporating isolated virtual bridge networks, persistent volumes, Nginx load balancing, and `cgroups` resource limits) and deploy to the Cloud VM.
  3. **Run Benchmarks & Gather Proof (Dec 5):** Execute load/stress experiments (e.g., `Locust` / `ab` + `docker stats`), collect real CSV logs, charts, and screenshots.
  4. **Model, Cite & Assemble Report + Video (Dec 5–6):** Produce Flowchart, Pseudocode, ERD, Architecture/Network Topology, UML/State diagrams; find real verifiable IEEE/Scholar papers; assemble the professor's Word template (`<student_number>.docx`); record the 5–10 min video; ZIP and upload to Drive/OneDrive; verify public link.
