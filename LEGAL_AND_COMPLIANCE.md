# Legal Notice, Compliance & Safety Disclaimer / 法律声明、合规边界与安全免责

> Applies to **AutoHMI-Open** (`https://github.com/RhysYoung007/AutoHMI-Open`) and all releases distributed under the [MIT License](LICENSE).

---

## 1. Independent Clean-Room Project & Non-Affiliation / 独立开源项目与无关联声明

- **AutoHMI-Open** is an independent, non-commercial open-source industrial engineering research and automation workbench.
- This project is **NOT affiliated with, endorsed by, sponsored by, or officially connected with** Weintek Labs., Inc. (威纶通), Siemens AG, OMRON Corporation, Rockwell Automation, Inovance Technology (汇川技术), CODESYS GmbH, or any other PLC/HMI hardware or software vendor.
- All third-party brand names, model numbers, protocol names, and software titles referenced in code, documentation, or catalogs remain the registered trademarks and property of their respective owners and are cited solely under **nominative fair use** for technical interoperability description.

---

## 2. Zero Vendor Intellectual Property & Clean-Room Boundary / 零原厂资产与洁净室红线

This public repository strictly excludes and will never distribute:
- Any vendor proprietary binaries, executables, `.dll` drivers, firmware, or installer packages;
- Any copyrighted vendor user manuals, `.chm` help files, or proprietary `.cmtp` / `.emtp` / `.cxob` / `.exob` project templates;
- Any encryption keys, hardcoded secrets, certificates, license files, or bypass/cracking tools;
- Any customer engineering files, real factory PLC programs, intranet credentials, or personally identifiable information (PII).

All binary container parsers and writers in `studio/backend/weintek_codec/` are Clean-Room implementations developed for interoperability, static auditing, and engineering quality assurance.

---

## 3. User Responsibility for Keys, Files & Local Software / 密钥与本机软件合规责任

- Optional **Tier 2** archive reading/writing features require the user to explicitly provide an environment variable (`WEINVIEW_CMTP_AES_KEY`) and operate exclusively on files owned or legally authorized by the user.
- Optional **Tier 3** local compiler/simulator adapters invoke only legally licensed software independently installed by the user on their own workstation.
- Users are solely responsible for ensuring that their use of this tool complies with applicable local laws, copyright/interoperability statutes, enterprise security policies, and third-party software EULAs.

---

## 4. Industrial Equipment Safety & No-Warranty Disclaimer / 工业设备安全与免责声明

This software is provided **"AS IS"**, WITHOUT WARRANTY OF ANY KIND, express or implied, as stated in the [MIT License](LICENSE).

**CRITICAL INDUSTRIAL SAFETY WARNING / 重要工业安全警示**：
- Automated HMI generation, restyling, tag cross-checking, and offline auditing **CANNOT replace qualified industrial control engineering review**.
- Before downloading any generated or modified HMI project to a physical operator panel or connecting it to a live PLC / industrial machine, a qualified automation engineer **MUST**:
  1. Perform full offline compilation and simulator verification;
  2. Independently verify every PLC register address, data type, scaling factor, read/write direction, and safety-interlock / emergency-stop circuit;
  3. Validate runtime behavior in a safe test environment before production commissioning.
- In no event shall the authors or copyright holders be liable for any direct, indirect, incidental, or consequential damages, including but not limited to equipment damage, production downtime, data loss, or personal injury arising from the use of this software.

---

## 5. Intellectual Property Inquiries / 权利人反馈通道

If any rights holder believes any file, docstring, or reference in this repository requires clarification, attribution adjustment, or removal, please open a GitHub Issue at `https://github.com/RhysYoung007/AutoHMI-Open/issues` with specific file paths and details for prompt review and remediation.
