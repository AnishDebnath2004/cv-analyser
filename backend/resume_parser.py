import re
import io
import os
import sys
import zlib
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
from pypdf import PdfReader
import docx

# Ensure both current directory and parent directory are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_current_dir)
if _current_dir not in sys.path:
    sys.path.insert(0, _current_dir)
if _parent_dir not in sys.path:
    sys.path.insert(0, _parent_dir)

try:
    from backend.models import ParsedResume, CategorizedSkills, WorkExperience, Education
except ImportError:
    from models import ParsedResume, CategorizedSkills, WorkExperience, Education

# Comprehensive skill dictionaries covering Tech, Data, Business, Operations & Client Success
TECH_SKILLS_TAXONOMY = {
    "programming_languages": [
        "python", "javascript", "typescript", "java", "c++", "c#", "c", "golang", "go",
        "rust", "ruby", "php", "swift", "kotlin", "scala", "r", "dart", "bash", "shell",
        "powershell", "zsh", "perl", "raku", "lua", "groovy", "matlab", "julia", "haskell",
        "elixir", "erlang", "clojure", "f#", "ocaml", "elm", "purescript", "zig", "mojo",
        "odin", "gleam", "nim", "fortran", "cobol", "objective-c", "solidity", "vyper",
        "vhdl", "verilog", "systemverilog", "webassembly", "wasm", "cuda", "glsl", "wgsl",
        "vba", "vb.net", "apex", "abap", "pl/sql", "t-sql", "sql", "html", "html5", "css",
        "css3", "sass", "scss", "less", "hcl", "bicep", "nix"
    ],
    "frameworks_libraries": [
        "react", "react.js", "next.js", "nextjs", "remix", "vue", "vue.js", "nuxt.js",
        "angular", "svelte", "sveltekit", "solidjs", "qwik", "astro", "htmx", "node.js",
        "nodejs", "deno", "express", "express.js", "fastify", "hono", "koa", "django",
        "fastapi", "flask", "spring", "spring boot", "spring security", "hibernate",
        "quarkus", "micronaut", "ktor", "asp.net", "asp.net core", "entity framework",
        "blazor", "dotnet", ".net", "rails", "ruby on rails", "laravel", "symfony",
        "nestjs", "graphql", "rest api", "restful api", "grpc", "trpc", "redux", "zustand",
        "tanstack query", "tailwind", "tailwind css", "bootstrap", "material-ui", "shadcn/ui",
        "three.js", "d3.js", "prisma", "drizzle", "typeorm", "mongoose", "pydantic",
        "sqlalchemy", "celery", "playwright", "cypress", "jest", "vitest", "pytest",
        "react native", "flutter", "swiftui", "jetpack compose", "electron", "tauri",
        "tokio", "axum", "actix web", "phoenix framework"
    ],
    "cloud_devops": [
        "aws", "amazon web services", "azure", "microsoft azure", "gcp", "google cloud",
        "google cloud platform", "oracle cloud", "digitalocean", "vercel", "netlify",
        "cloudflare", "cloudflare workers", "heroku", "render", "fly.io", "docker",
        "docker compose", "podman", "kubernetes", "k8s", "helm", "argocd", "fluxcd",
        "istio", "terraform", "opentofu", "pulumi", "ansible", "jenkins", "ci/cd",
        "continuous integration", "github actions", "gitlab ci", "circleci",
        "prometheus", "grafana", "datadog", "new relic", "splunk", "opentelemetry",
        "sentry", "linux", "ubuntu", "debian", "rhel", "alpine linux", "nginx",
        "apache", "caddy", "traefik", "cloudformation", "aws cdk", "serverless",
        "microservices"
    ],
    "databases_data": [
        "postgresql", "postgres", "mysql", "mongodb", "redis", "valkey", "memcached",
        "cassandra", "scylladb", "elasticsearch", "opensearch", "snowflake", "bigquery",
        "redshift", "dynamodb", "sqlite", "oracle", "oracle database", "mariadb",
        "cockroachdb", "tidb", "yugabytedb", "planetscale", "clickhouse", "duckdb",
        "neo4j", "timescaledb", "influxdb", "supabase", "firebase", "pinecone",
        "weaviate", "qdrant", "milvus", "chromadb", "pgvector", "spark", "apache spark",
        "pyspark", "flink", "kafka", "apache kafka", "rabbitmq", "airflow",
        "apache airflow", "dagster", "prefect", "dbt", "airbyte", "fivetran", "trino",
        "presto", "apache iceberg", "delta lake", "hadoop", "etl"
    ],
    "ai_ml_analytics": [
        "machine learning", "deep learning", "artificial intelligence", "pytorch",
        "tensorflow", "keras", "jax", "scikit-learn", "sklearn", "xgboost", "lightgbm",
        "catboost", "pandas", "numpy", "polars", "dask", "scipy", "hugging face",
        "langchain", "langgraph", "llamaindex", "vllm", "ollama", "mlflow",
        "weights & biases", "optuna", "spacy", "nltk", "streamlit", "gradio", "llm",
        "large language models", "nlp", "natural language processing", "computer vision",
        "opencv", "tableau", "power bi", "looker", "apache superset", "metabase",
        "data analysis", "data visualization", "predictive modeling", "generative ai",
        "gemini", "openai", "kpi reporting", "kpi"
    ],
    "tools_platforms": [
        "git", "github", "gitlab", "bitbucket", "jira", "confluence", "linear",
        "figma", "postman", "insomnia", "docker desktop", "visual studio code",
        "vscode", "vs code", "cursor", "pycharm", "intellij", "neovim", "webpack",
        "vite", "turborepo", "eslint", "prettier", "npm", "yarn", "pnpm", "poetry",
        "pip", "conda", "bazel", "cmake", "sonarqube", "snyk", "trivy", "hashicorp vault",
        "swagger", "openapi", "databricks", "jupyter", "microsoft excel", "excel",
        "pivottables", "vlookup", "google workspace", "salesforce", "salesforce crm",
        "hubspot", "servicenow", "asana", "notion", "trello", "sap", "quickbooks",
        "zendesk", "crm"
    ],
    "business_operations": [
        "operations management", "workflow optimization", "sop documentation", "sop",
        "standard operating procedures", "vendor management", "inventory management",
        "inventory reconciliation", "quality assurance", "compliance", "account onboarding",
        "client onboarding", "sla management", "sla", "escalation management",
        "procurement", "logistics", "supply chain", "budget reconciliation",
        "lean six sigma", "six sigma", "process mapping", "root-cause analysis",
        "process improvement", "financial accounting", "order processing",
        "client success", "customer success", "account management"
    ],
    "soft_skills": [
        "leadership", "agile", "scrum", "kanban", "problem solving", "critical thinking",
        "team collaboration", "communication", "project management", "project coordination",
        "mentorship", "strategic planning", "stakeholder management", "time management",
        "cross-functional", "executive reporting"
    ]
}


class ResumeParser:
    @staticmethod
    def _parse_tounicode_cmap(stream_bytes: bytes) -> Tuple[Dict[int, str], int]:
        """Parse a PDF ToUnicode CMap stream into (char_map, code_byte_len)."""
        try:
            txt = zlib.decompress(stream_bytes).decode("latin1", errors="ignore")
        except Exception:
            txt = stream_bytes.decode("latin1", errors="ignore")

        hex_len = 2
        cs_match = re.search(r"begincodespacerange.*?<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", txt, re.S)
        if cs_match and len(cs_match.group(1)) >= 4:
            hex_len = 4

        cmap: Dict[int, str] = {}
        for sec in re.findall(r"beginbfchar(.*?)endbfchar", txt, re.S):
            for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", sec):
                try:
                    code = int(src, 16)
                    if len(dst) > 4:
                        chars = "".join(chr(int(dst[k:k + 4], 16)) for k in range(0, len(dst), 4))
                    else:
                        chars = chr(int(dst, 16))
                    cmap[code] = chars
                except ValueError:
                    pass

        for sec in re.findall(r"beginbfrange(.*?)endbfrange", txt, re.S):
            for s1, s2, d in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", sec):
                try:
                    a, b, dv = int(s1, 16), int(s2, 16), int(d, 16)
                    if b - a <= 4096:
                        for k in range(a, b + 1):
                            cmap[k] = chr(dv + (k - a))
                except ValueError:
                    pass

        return cmap, hex_len

    @classmethod
    def _extract_text_via_tounicode_fallback(cls, file_bytes: bytes) -> str:
        """
        Pure-Python fallback extractor for PDFs (such as Chromium/Skia Type3 PDFs)
        when pypdf extracts garbled, unspaced, or empty text.
        """
        if not file_bytes or b"%PDF" not in file_bytes[:64]:
            return ""

        objs: Dict[int, bytes] = {}
        for m in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)endobj", file_bytes, re.S):
            try:
                objs[int(m.group(1))] = m.group(2)
            except ValueError:
                pass

        if not objs:
            return ""

        def get_stream(oid: int) -> bytes:
            body = objs.get(oid, b"")
            sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
            if not sm:
                return b""
            raw = sm.group(1)
            if b"/FlateDecode" in body or raw[:1] == b"\x78":
                try:
                    return zlib.decompress(raw)
                except Exception:
                    return raw
            return raw

        font_cmaps: Dict[int, Tuple[Dict[int, str], int]] = {}
        for oid, body in objs.items():
            if b"/ToUnicode" in body:
                tu_m = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", body)
                if tu_m:
                    tu_stream = get_stream(int(tu_m.group(1)))
                    if tu_stream:
                        font_cmaps[oid] = cls._parse_tounicode_cmap(tu_stream)

        def decode_hex(hex_str: str, cmap: Dict[int, str], hex_len: int) -> str:
            step = hex_len if hex_len in (2, 4) else 2
            chars = []
            for idx in range(0, len(hex_str) - step + 1, step):
                code = int(hex_str[idx:idx + step], 16)
                if code in cmap:
                    chars.append(cmap[code])
                elif 32 <= code <= 126:
                    chars.append(chr(code))
            return "".join(chars)

        def decode_literal(lit_str: str) -> str:
            return (
                lit_str.replace(r"\(", "(")
                .replace(r"\)", ")")
                .replace(r"\\", "\\")
                .replace(r"\n", "\n")
                .replace(r"\r", " ")
                .replace(r"\t", " ")
            )

        page_objs = [
            (oid, body)
            for oid, body in objs.items()
            if re.search(rb"/Type\s*/Page\b(?!s)", body) and b"/Contents" in body
        ]
        # Fallback if pages omit /Type /Page ordering or structure
        if not page_objs:
            content_streams = [get_stream(oid) for oid in sorted(objs.keys()) if b"BT" in get_stream(oid)]
            page_entries = [({}, content_streams)]
        else:
            page_entries = []
            for _, pbody in page_objs:
                fmap: Dict[str, Tuple[Dict[int, str], int]] = {}
                for fm in re.finditer(rb"/(F\d+)\s+(\d+)\s+0\s+R", pbody):
                    fname = fm.group(1).decode("ascii", errors="ignore")
                    foid = int(fm.group(2))
                    if foid in font_cmaps:
                        fmap[fname] = font_cmaps[foid]
                streams: List[bytes] = []
                cm_arr = re.search(rb"/Contents\s*\[([^\]]+)\]", pbody)
                cm_one = re.search(rb"/Contents\s+(\d+)\s+0\s+R", pbody)
                if cm_arr:
                    for ref in re.findall(rb"(\d+)\s+0\s+R", cm_arr.group(1)):
                        streams.append(get_stream(int(ref)))
                elif cm_one:
                    streams.append(get_stream(int(cm_one.group(1))))
                page_entries.append((fmap, streams))

        # Global fallback font map across all pages
        global_fmap: Dict[str, Tuple[Dict[int, str], int]] = {}
        for fmap, _ in page_entries:
            global_fmap.update(fmap)

        pages_text: List[str] = []
        for fmap, streams in page_entries:
            active_fmap = fmap or global_fmap
            lines_out: List[str] = []
            cur_line: List[str] = []
            last_y: Optional[float] = None
            cur_font = ""

            for st in streams:
                txt = st.decode("latin1", errors="ignore")
                for bt in re.findall(r"\bBT\b(.*?)\bET\b", txt, re.S):
                    fm = re.search(r"/(F\d+)\s+[\d.]+\s+Tf", bt)
                    if fm:
                        cur_font = fm.group(1)
                    cmap, hex_len = active_fmap.get(cur_font, ({}, 2))

                    tm = re.search(r"[\d.-]+\s+[\d.-]+\s+[\d.-]+\s+[\d.-]+\s+([\d.-]+)\s+([\d.-]+)\s+Tm", bt)
                    y_pos = float(tm.group(2)) if tm else None
                    if y_pos is not None and last_y is not None and abs(y_pos - last_y) > 2.5:
                        joined = "".join(cur_line).strip()
                        if joined:
                            lines_out.append(joined)
                        cur_line = []

                    seg_parts: List[str] = []
                    # Extract <hex> Tj, (lit) Tj, and [...] TJ segments in appearance order
                    for tok in re.finditer(r"(<[0-9A-Fa-f]+>|\((?:\\.|[^\\)])*\))\s*Tj|\[(.*?)\]\s*TJ", bt, re.S):
                        if tok.group(1):
                            raw_tok = tok.group(1)
                            if raw_tok.startswith("<"):
                                seg_parts.append(decode_hex(raw_tok[1:-1], cmap, hex_len))
                            else:
                                seg_parts.append(decode_literal(raw_tok[1:-1]))
                        elif tok.group(2):
                            for sub in re.finditer(r"<([0-9A-Fa-f]+)>|\(((?:\\.|[^\\)])*)\)", tok.group(2)):
                                if sub.group(1) is not None:
                                    seg_parts.append(decode_hex(sub.group(1), cmap, hex_len))
                                elif sub.group(2) is not None:
                                    seg_parts.append(decode_literal(sub.group(2)))

                    seg = "".join(seg_parts)
                    if seg:
                        if cur_line and not cur_line[-1].endswith(" ") and not seg.startswith(" "):
                            cur_line.append(" ")
                        cur_line.append(seg)
                    if y_pos is not None:
                        last_y = y_pos

            trailing = "".join(cur_line).strip()
            if trailing:
                lines_out.append(trailing)
            if lines_out:
                pages_text.append("\n".join(lines_out))

        return "\n\n".join(pages_text).strip()

    @classmethod
    def extract_text_from_pdf(cls, file_bytes: bytes) -> str:
        """Extract plain text from PDF bytes using pypdf, with ToUnicode fallback for Type3/Chromium PDFs."""
        pypdf_text = ""
        pypdf_err: Optional[Exception] = None
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            text_parts = []
            for page in reader.pages:
                page_text = page.extract_text()
                if isinstance(page_text, str) and page_text:
                    text_parts.append(page_text)
            pypdf_text = "\n".join(text_parts).strip()
        except Exception as e:
            pypdf_err = e

        pypdf_words = pypdf_text.split()
        avg_word_len = (sum(len(w) for w in pypdf_words) / len(pypdf_words)) if pypdf_words else 999.0
        needs_fallback = (
            pypdf_err is not None
            or len(pypdf_words) < 25
            or avg_word_len > 15.0
            or (len(file_bytes) > 4096 and not cls.validate_is_resume(pypdf_text)[0])
        )

        if needs_fallback:
            fallback_text = cls._extract_text_via_tounicode_fallback(file_bytes)
            fallback_words = fallback_text.split()
            if len(fallback_words) >= 25:
                fallback_avg = sum(len(w) for w in fallback_words) / len(fallback_words)
                if (
                    pypdf_err is not None
                    or len(pypdf_words) < 25
                    or avg_word_len > 15.0
                    or fallback_avg < avg_word_len
                    or cls.validate_is_resume(fallback_text)[0]
                ):
                    return fallback_text

        if pypdf_err is not None and not pypdf_text:
            raise ValueError(f"Failed to parse PDF document: {str(pypdf_err)}")

        return pypdf_text

    @staticmethod
    def extract_text_from_docx(file_bytes: bytes) -> str:
        """Extract plain text from Word (.docx) bytes."""
        try:
            doc = docx.Document(io.BytesIO(file_bytes))
            text_parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    text_parts.extend([cell.text.strip() for cell in row.cells if cell.text.strip()])
            return "\n".join(text_parts).strip()
        except Exception as e:
            raise ValueError(f"Failed to parse DOCX document: {str(e)}")

    @staticmethod
    def _collapse_spaced_heading(line: str) -> str:
        """Collapse letter-spaced PDF headings like 'P R O F E S S I O N A L   S U M M A R Y'."""
        if re.match(r"^(?:[A-Za-z&/]\s+){2,}[A-Za-z&/](?:\s{2,}(?:[A-Za-z&/]\s+)*[A-Za-z&/])*$", line):
            return " ".join(re.sub(r"\s+", "", word) for word in re.split(r"\s{2,}", line))
        return line

    @staticmethod
    def _extract_international_phone(text: str) -> Optional[str]:
        """Extract US or international phone numbers (7-15 digits) without matching year spans."""
        candidates = re.findall(r"(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,4}\d{2,5}", text)
        for cand in candidates:
            digits = re.sub(r"\D", "", cand)
            if 7 <= len(digits) <= 15 and not re.match(r"^(?:19|20)\d{2}(?:19|20)\d{2}$", digits):
                return cand.strip()
        return None

    @classmethod
    def validate_is_resume(cls, text: str) -> Tuple[bool, str]:
        """
        Determines whether the provided document text is a valid resume/CV.
        Evaluates positive resume structure across all domains first so legitimate resumes
        containing industry nouns (e.g. 'invoices', 'purchase orders', 'contracts') are accepted.
        """
        if not text or not text.strip():
            return False, "The uploaded file contains no readable text. Please upload a valid PDF, DOCX, or text file."

        clean = text.strip()
        words = clean.split()
        if len(words) < 25 or len(clean) < 120:
            return False, "The uploaded document contains too little text to be a resume. Please upload a complete resume or CV."

        lower = clean.lower()
        lines = [line.strip() for line in clean.splitlines() if line.strip()]

        # =========================================================================
        # 1. POSITIVE RESUME STRUCTURE EVALUATION (Evaluated first)
        # =========================================================================

        exp_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:professional\s+|work\s+|career\s+|relevant\s+|industry\s+|employment\s+|leadership\s+)?(?:experience|employment|work\s+history|career\s+history|internships?)|internship\s+experience)(?:\s*(?:&|and)\s*[a-z\s]+)?\s*[:]?$",
            re.IGNORECASE
        )
        edu_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:academic\s+|educational\s+)?(?:education|qualifications|academic\s+background|academics)(?:\s*(?:&|and)\s*[a-z\s]+)?)\s*[:]?$",
            re.IGNORECASE
        )
        skills_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:technical\s+|core\s+|professional\s+|key\s+|business\s+)?(?:skills|competencies|technologies|tech\s+stack|tools\s*(?:&|and)\s*technologies|areas\s+of\s+expertise|skills\s*(?:&|and)\s*(?:competencies|tools|expertise)))\s*[:]?$",
            re.IGNORECASE
        )
        proj_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:key\s+|personal\s+|academic\s+|technical\s+|selected\s+)?(?:projects|portfolio))\s*[:]?$",
            re.IGNORECASE
        )
        sum_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:professional\s+|career\s+|executive\s+)?(?:summary|profile|objective|about\s+me|highlights))\s*[:]?$",
            re.IGNORECASE
        )
        cert_pattern = re.compile(
            r"^(?:(?:\d+[\.\)]\s*)?(?:licenses\s*(?:&|and)\s*)?(?:certifications?|credentials|achievements?|awards|leadership|honors)(?:\s*(?:&|and)\s*(?:leadership|activities|awards|honors|training))?)\s*[:]?$",
            re.IGNORECASE
        )

        has_exp = False
        has_edu = False
        has_skills = False
        has_proj = False
        has_sum = False
        has_cert = False

        for line in lines:
            cleaned_line = cls._collapse_spaced_heading(line.strip("#*-_ \t"))
            if not cleaned_line or len(cleaned_line) > 65:
                continue
            if exp_pattern.match(cleaned_line):
                has_exp = True
            elif edu_pattern.match(cleaned_line):
                has_edu = True
            elif skills_pattern.match(cleaned_line):
                has_skills = True
            elif proj_pattern.match(cleaned_line):
                has_proj = True
            elif sum_pattern.match(cleaned_line):
                has_sum = True
            elif cert_pattern.match(cleaned_line):
                has_cert = True
            elif not re.search(r"[a-z]{2}\s+[a-z]{2}", cleaned_line):
                compact = re.sub(r"\s+", "", cleaned_line).lower()
                if re.match(r"^(?:\d+[.)]?)?(?:professional|work|career|relevant|industry|employment|leadership)?(?:experience|employment|workhistory|careerhistory|internships?)$", compact):
                    has_exp = True
                elif re.match(r"^(?:\d+[.)]?)?(?:academic|educational)?(?:education|qualifications|academicbackground|academics)$", compact):
                    has_edu = True
                elif re.match(r"^(?:\d+[.)]?)?(?:technical|core|professional|key|business)?(?:skills|competencies|technologies|techstack|tools(?:&|and)technologies|areasofexpertise)$", compact):
                    has_skills = True
                elif re.match(r"^(?:\d+[.)]?)?(?:key|personal|academic|technical|selected)?(?:projects|portfolio)$", compact):
                    has_proj = True
                elif re.match(r"^(?:\d+[.)]?)?(?:professional|career|executive)?(?:summary|profile|objective|aboutme|highlights)$", compact):
                    has_sum = True
                elif re.match(r"^(?:\d+[.)]?)?(?:licenses(?:&|and)?)?(?:certifications?|credentials|achievements?|awards|leadership|honors)(?:(?:&|and)(?:leadership|activities|awards|honors|training))?$", compact):
                    has_cert = True

        # Support single-line or merged PDF headings
        for line in lines:
            if re.match(r"^(?:technical\s+|core\s+|key\s+)?(?:skills|competencies)\s*:\s*[a-zA-Z]", line, re.I):
                has_skills = True
            if re.match(r"^(?:education|degree)\s*:\s*[a-zA-Z]", line, re.I):
                has_edu = True
            if re.match(r"^(?:experience|work\s+history)\s*:\s*[a-zA-Z]", line, re.I):
                has_exp = True
            if re.match(r"^(?:PROFESSIONAL\s+SUMMARY|EXECUTIVE\s+SUMMARY|CORE\s+COMPETENCIES|PROFESSIONAL\s+EXPERIENCE|WORK\s+EXPERIENCE|EDUCATION|CERTIFICATIONS(?:\s*&\s*LEADERSHIP)?)\b", line):
                if line.startswith(("PROFESSIONAL SUMMARY", "EXECUTIVE SUMMARY")):
                    has_sum = True
                elif line.startswith("CORE COMPETENCIES"):
                    has_skills = True
                elif line.startswith(("PROFESSIONAL EXPERIENCE", "WORK EXPERIENCE")):
                    has_exp = True
                elif line.startswith("EDUCATION"):
                    has_edu = True
                elif line.startswith("CERTIFICATIONS"):
                    has_cert = True

        section_count = sum([has_exp, has_edu, has_skills, has_proj, has_sum, has_cert])

        # Candidate contact signals
        has_email = bool(re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", clean))
        has_phone = cls._extract_international_phone(clean) is not None
        has_profile = bool(re.search(r"linkedin\.com/in/|github\.com/|gitlab\.com/", lower))
        contact_count = sum([has_email, has_phone, has_profile])

        # Career timeline and credentials across all industries
        has_date_range = bool(re.search(
            r"\b(?:19|20)\d{2}\s*(?:-|–|—|to)\s*(?:(?:19|20)\d{2}|present|current)\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(?:19|20)\d{2}\s*(?:-|–|—|to)\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(?:19|20)\d{2}|present|current)\b",
            lower
        ))
        has_degree = bool(re.search(r"\b(bachelor|master|b\.?tech|m\.?tech|b\.?e\b|m\.?e\b|b\.?s\b|m\.?s\b|b\.?sc\b|m\.?sc\b|b\.?b\.?a\b|m\.?b\.?a\b|b\.?com\b|m\.?com\b|b\.?a\b|m\.?a\b|bca|mca|ph\.?d|ll\.?b|ll\.?m|diploma|degree\s+in|university|college|institute|cgpa|gpa)\b", lower))
        has_roles = bool(re.search(r"\b(software\s+engineer|web\s+developer|developer|engineer|full\s*stack|backend|frontend|data\s+scientist|product\s+manager|devops|cloud\s+architect|coordinator|associate|specialist|administrator|manager|director|executive|analyst|consultant|officer|representative|lead|supervisor|accountant|auditor|recruiter|designer|operations|client\s+success|customer\s+success|intern|trainee)\b", lower))

        career_score = sum([has_date_range, has_degree, has_roles])

        has_strong_resume_evidence = (
            (section_count >= 2 and (has_exp or has_edu or has_skills))
            or (section_count >= 1 and contact_count >= 2 and career_score >= 2)
        )

        # =========================================================================
        # 2. SPECIFIC NON-RESUME DOCUMENT DISQUALIFIERS
        # =========================================================================

        if not has_strong_resume_evidence:
            # A. Job Descriptions / Vacancy Announcements
            jd_patterns = [
                r"\b(?:job|position|role)\s+description\b",
                r"\b(?:about\s+the|position|role)\s+overview\b",
                r"\bwe\s+are\s+(?:looking\s+for|seeking|hiring)\b",
                r"\bwhat\s+you(?:\'ll|\s+will)\s+do\b",
                r"\bwhat\s+we(?:\'re|\s+are)?\s+offer(?:ing)?\b",
                r"\bkey\s+responsibilities\s*:",
                r"\b(?:minimum|preferred|basic)\s+qualifications\s*:",
                r"\bresponsibilities\s*:\s*",
                r"\brequirements\s*:\s*",
                r"\bequal\s+opportunity\s+employer\b",
                r"\bhow\s+to\s+apply\b",
                r"\bapply\s+(?:for\s+this\s+job|now\b|at\s+https?:)",
                r"\bsubmit\s+your\s+application\b",
                r"\bsalary\s+range\s*:\s*[\$\£\€\₹]?",
                r"\bthe\s+ideal\s+candidate\s+will\b",
                r"\breporting\s+to\s+the\b",
                r"\bcompensation\s+(?:&|and)\s+benefits\b",
            ]
            jd_score = sum(1 for p in jd_patterns if re.search(p, lower))
            if (re.search(r"\b(?:job\s+description|about\s+the\s+role|equal\s+opportunity\s+employer|how\s+to\s+apply|we\s+are\s+hiring|what\s+you\'ll\s+do)\b", lower) and jd_score >= 2) or jd_score >= 3:
                return False, "This document appears to be a job description or vacancy posting, not a candidate resume."

            # B. Offer Letters & Employment Agreements
            offer_patterns = [
                r"\boffer\s+of\s+employment\b",
                r"\bwe\s+are\s+pleased\s+to\s+offer\s+you\b",
                r"\bwe\s+are\s+excited\s+to\s+offer\s+you\b",
                r"\bformal\s+offer\b",
                r"\bemployment\s+agreement\b",
                r"\bacceptance\s+of\s+offer\b",
                r"\bterms\s+of\s+employment\b",
                r"\bappointment\s+letter\b",
                r"\bbase\s+salary\s+of\b",
                r"\bannual\s+base\s+salary\b",
                r"\bstarting\s+salary\s+of\b",
                r"\bstart\s+date\s+will\s+be\b",
                r"\bofficial\s+start\s+date\b",
                r"\bplease\s+sign\s+and\s+return\b",
                r"\bcontingent\s+upon\s+(?:a\s+)?background\s+check\b",
                r"\bat-will\s+employment\b",
            ]
            offer_score = sum(1 for p in offer_patterns if re.search(p, lower))
            if (re.search(r"\b(?:offer\s+of\s+employment|we\s+are\s+pleased\s+to\s+offer|employment\s+agreement|formal\s+offer|appointment\s+letter)\b", lower) and offer_score >= 1) or offer_score >= 2:
                return False, "This document appears to be an employment offer letter or contract, not a candidate resume."

            # C. Letters of Recommendation (LOR) & References
            lor_patterns = [
                r"\bletter\s+of\s+recommendation\b",
                r"\brecommendation\s+letter\b",
                r"\bto\s+whom\s+it\s+may\s+concern\b",
                r"\bi\s+am\s+(?:writing|pleased)\s+to\s+recommend\b",
                r"\bi\s+(?:wholeheartedly|strongly|highly)\s+recommend\b",
                r"\bit\s+is\s+(?:with\s+great\s+pleasure|my\s+pleasure)\s+to\s+recommend\b",
                r"\bletter\s+of\s+reference\b",
                r"\brecommend\s+[a-z\s]+\s+for\s+(?:admission|the\s+position)\b",
            ]
            lor_score = sum(1 for p in lor_patterns if re.search(p, lower))
            if lor_score >= 1 and (re.search(r"\b(?:to\s+whom\s+it\s+may\s+concern|letter\s+of\s+recommendation|recommendation\s+letter)\b", lower) or lor_score >= 2):
                return False, "This document appears to be a letter of recommendation or reference letter, not a candidate resume."

            # D. Certificates, Diplomas & Course Credentials
            cert_patterns = [
                r"\bcertificate\s+of\s+(?:completion|achievement|participation|appreciation|attendance|excellence)\b",
                r"\bthis\s+is\s+to\s+certify\s+that\b",
                r"\bthis\s+certificate\s+is\s+(?:proudly\s+)?awarded\s+to\b",
                r"\bhereby\s+certifies\s+that\b",
                r"\bhas\s+successfully\s+completed\s+(?:the\s+)?(?:course|program|training|specialization)\b",
                r"\bhas\s+demonstrated\s+proficiency\s+in\b",
                r"\bcertificate\s+id\s*:\s*[a-z0-9_-]+",
                r"\bcredential\s+id\s*:\s*[a-z0-9_-]+",
                r"\bverify\s+at\s*:\s*https?://",
            ]
            cert_score = sum(1 for p in cert_patterns if re.search(p, lower))
            if cert_score >= 1 and (re.search(r"\b(?:certificate\s+of\s+(?:completion|achievement|participation)|this\s+is\s+to\s+certify\s+that|hereby\s+certifies\s+that|has\s+successfully\s+completed)\b", lower) or cert_score >= 2):
                return False, "This document appears to be a course certificate or credential award, not a complete resume."

            # E. Invoices, Receipts & Financial Documents (require explicit invoice number/markers)
            invoice_patterns = [
                r"\btax\s+invoice\b",
                r"\binvoice\s*(?:#|no\.?|number)\s*[:.]?\s*[a-z0-9_-]+",
                r"\b(?:amount|total|balance)\s+due\s*:\s*[\$\£\€\₹]?",
                r"\b(?:subtotal|total\s+amount)\s*:\s*[\$\£\€\₹]?",
                r"\bbill\s+to\s*:\s*",
                r"\bship\s+to\s*:\s*",
                r"\bpayment\s+(?:terms|due\s+date|method)\s*:",
                r"\bremit\s+(?:payment\s+)?to\b",
                r"\bpurchase\s+order\s*(?:#|no\.?|number)\s*[:.]?\s*[a-z0-9_-]+",
                r"\bstatement\s+of\s+account\b",
                r"\bopening\s+balance\b",
            ]
            invoice_score = sum(1 for p in invoice_patterns if re.search(p, lower))
            if invoice_score >= 2:
                return False, "This document appears to be an invoice, billing receipt, or financial statement, not a resume."

            # F. Legal Contracts, Policies & Terms of Service
            legal_patterns = [
                r"\bterms\s+of\s+(?:service|use)\b",
                r"\bprivacy\s+policy\b",
                r"\bend\s+user\s+license\s+agreement\b",
                r"\bnon-disclosure\s+agreement\b",
                r"\barbitration\s+clause\b",
                r"\bgoverning\s+law\b",
                r"\bindemnif(?:y|ification|ities)\b",
                r"\bintellectual\s+property\s+rights\b",
                r"\bin\s+witness\s+whereof\b",
            ]
            legal_score = sum(1 for p in legal_patterns if re.search(p, lower))
            if legal_score >= 2:
                return False, "This document appears to be a legal terms, policy, or agreement document, not a resume."

            # G. Court Judgments, Rulings & Judicial Petitions
            court_patterns = [
                r"\b(?:in\s+the\s+supreme\s+court|in\s+the\s+high\s+court|in\s+the\s+district\s+court)\b",
                r"\b(?:civil|criminal)\s+appellate\s+jurisdiction\b",
                r"\bspecial\s+leave\s+petition\b",
                r"\b(?:civil|criminal)\s+appeal\s+no\b",
                r"\bwrit\s+petition\s*(?:\([a-z]+\))?\s*no\b",
                r"\b(?:appellant|respondent|petitioner)\s*\(s\)",
                r"\bj\s*u\s*d\s*g\s*m\s*e\s*n\s*t\b",
                r"\bleave\s+granted\b",
                r"\bimpugned\s+(?:judgment|order)\b",
                r"\blearned\s+(?:senior\s+)?(?:advocate|counsel)\b",
                r"\binterlocutory\s+application\b",
                r"\bquashed\s+and\s+set\s+aside\b",
            ]
            court_score = sum(1 for p in court_patterns if re.search(p, lower))
            if court_score >= 2:
                return False, "This document appears to be a court judgment, legal ruling, or judicial petition, not a candidate resume."

            # H. Academic Syllabi, Assignments & Lab Reports
            academic_course_patterns = [
                r"\bcourse\s+syllabus\b",
                r"\bsyllabus\s+for\b",
                r"\bgrading\s+policy\b",
                r"\boffice\s+hours\s*:\s*",
                r"\bprerequisites\s*:\s*",
                r"\blab\s+report\s*:\s*",
                r"\bassignment\s*#\s*\d+",
                r"\bhomework\s*#\s*\d+",
                r"\bproblem\s+set\s*#?\s*\d+",
                r"\blecture\s+notes\b",
                r"\bteaching\s+assistant\s*:\s*",
            ]
            academic_course_score = sum(1 for p in academic_course_patterns if re.search(p, lower))
            if academic_course_score >= 2:
                return False, "This document appears to be an academic course syllabus or assignment, not a candidate resume."

            # I. Research Papers & Journal Articles
            research_paper_patterns = [
                r"\babstract\s*:\s*\n",
                r"\bdoi\s*:\s*10\.\d{4,9}/",
                r"\bliterature\s+review\b",
                r"\bproceedings\s+of\s+the\b",
                r"\bconcluding\s+remarks\b",
                r"\bmaterials\s+and\s+methods\b",
                r"\bresults\s+and\s+discussion\b",
            ]
            research_paper_score = sum(1 for p in research_paper_patterns if re.search(p, lower))
            if research_paper_score >= 2:
                return False, "This document appears to be an academic research paper or journal publication, not a candidate resume."

        # =========================================================================
        # 3. POSITIVE ACCEPTANCE THRESHOLDS
        # =========================================================================

        if section_count >= 2:
            return True, ""

        if section_count >= 1 and (contact_count >= 1 or career_score >= 2):
            return True, ""

        if contact_count >= 2 and career_score >= 2:
            return True, ""

        return False, "This document does not appear to be a resume. It is missing standard resume sections such as work experience, education, or professional skills."

    @classmethod
    def extract_contact_info(cls, text: str) -> Dict[str, Any]:
        """Extract candidate name, email, phone, and online profiles."""
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        
        # Name heuristic: First bold/prominent header line that isn't a section, job title, or contact info
        full_name = "Candidate"
        ignored_name_words = {
            "professional", "experience", "education", "projects", "skills", "certifications",
            "summary", "profile", "objective", "curriculum", "vitae", "resume", "contact",
            "details", "information", "work", "history", "academic", "background", "personal",
            "activities", "languages", "interests", "hobbies", "declaration", "references",
            "career", "developer", "engineer", "candidate", "internship", "internships", "software",
            "engineering", "intern", "trainee", "architect", "manager", "specialist", "consultant",
            "analyst", "operations", "administration", "coordinator", "associate", "competencies"
        }
        for line in lines[:8]:
            clean = line.strip(" :#=-_")
            if "@" in clean or re.search(r"\d", clean) or "http" in clean.lower() or "github" in clean.lower() or "linkedin" in clean.lower():
                continue
            words = [w.lower() for w in re.findall(r"[^\W\d_]+", clean, flags=re.UNICODE)]
            if not words or any(w in ignored_name_words for w in words):
                continue
            if len(words) in [2, 3, 4] and len(clean) < 48 and all(len(w) >= 1 for w in words):
                full_name = clean
                break

        if full_name == "Candidate":
            linkedin_match = re.search(r"linkedin\.com/in/([a-zA-Z0-9_\-]+)", text)
            if linkedin_match:
                slug = linkedin_match.group(1).replace("-", " ").replace("_", " ")
                slug_words = [w.title() for w in re.findall(r"[A-Za-z]+", slug) if len(w) > 1 and not any(ch.isdigit() for ch in w)]
                if slug_words:
                    full_name = " ".join(slug_words)

        email_match = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
        email = email_match.group(0) if email_match else None

        phone = cls._extract_international_phone(text)

        links = []
        for match in re.finditer(r"(https?://[^\s]+|github\.com/[^\s]+|linkedin\.com/in/[^\s]+)", text):
            url = match.group(0).rstrip(".,;")
            if url not in links:
                links.append(url)

        return {
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "links": links
        }

    @classmethod
    def extract_skills(cls, text: str, sections: Optional[Dict[str, List[str]]] = None) -> CategorizedSkills:
        """
        Extract and categorize technical & domain skills found in resume text.
        Prioritizes skills, projects, experience, internships, and summary sections.
        Strictly excludes academic education/coursework lines and address/contact lines to prevent false matches.
        """
        if sections:
            relevant_lines = []
            if sections.get("skills"):
                relevant_lines.extend(sections["skills"])
            if sections.get("projects"):
                relevant_lines.extend(sections["projects"])
            if sections.get("experience"):
                relevant_lines.extend(sections["experience"])
            if sections.get("internships"):
                relevant_lines.extend(sections["internships"])
            if sections.get("summary"):
                relevant_lines.extend(sections["summary"])
            if sections.get("certifications"):
                relevant_lines.extend(sections["certifications"])
            
            if not relevant_lines:
                relevant_lines = [l for l in text.split("\n") if not cls.is_education_line(l) and "@" not in l]
            search_text = " \n ".join(relevant_lines)
        else:
            search_text = "\n".join([l for l in text.split("\n") if not cls.is_education_line(l) and "@" not in l])

        search_text_lower = " " + search_text.lower() + " "
        
        categorized = {
            "programming_languages": [],
            "frameworks_libraries": [],
            "cloud_devops": [],
            "databases_data": [],
            "ai_ml_analytics": [],
            "tools_platforms": [],
            "business_operations": [],
            "soft_skills": [],
            "all_skills": []
        }

        SKILL_DISPLAY_OVERRIDES = {
            "aws": "AWS", "gcp": "GCP", "k8s": "K8s", "sql": "SQL",
            "html": "HTML", "html5": "HTML5", "css": "CSS", "css3": "CSS3",
            "scss": "SCSS", "ci/cd": "CI/CD", "api": "API", "rest api": "REST API",
            "restful api": "RESTful API", "grpc": "gRPC", "trpc": "tRPC",
            "graphql": "GraphQL", "nlp": "NLP", "llm": "LLM", "llms": "LLMs",
            "etl": "ETL", "da": "DA", "sop": "SOP", "sla": "SLA", "crm": "CRM",
            "kpi": "KPI", "sap": "SAP", "hcl": "HCL", "vba": "VBA", "vb.net": "VB.NET",
            "abap": "ABAP", "cobol": "COBOL", "vhdl": "VHDL", "cuda": "CUDA",
            "glsl": "GLSL", "wgsl": "WGSL", "wasm": "Wasm", "htmx": "HTMX",
            "solidjs": "SolidJS", "sveltekit": "SvelteKit", "tailwind": "Tailwind CSS",
            "tailwind css": "Tailwind CSS", "vllm": "vLLM", "mlflow": "MLflow",
            "nltk": "NLTK", "spacy": "spaCy", "xgboost": "XGBoost",
            "lightgbm": "LightGBM", "catboost": "CatBoost", "openai": "OpenAI",
            "numpy": "NumPy", "scipy": "SciPy", "opencv": "OpenCV",
            "scikit-learn": "Scikit-learn", "sklearn": "Scikit-learn",
            "javascript": "JavaScript", "typescript": "TypeScript",
            "go": "Go", "golang": "Go", "zig": "Zig", "nim": "Nim",
            "lua": "Lua", "elm": "Elm", "koa": "Koa", "zsh": "Zsh",
            "git": "Git", "dbt": "dbt", "npm": "npm", "pip": "pip", "jax": "JAX",
            "vs code": "VS Code", "vscode": "VS Code", "visual studio code": "VS Code",
            "neovim": "Neovim", "powershell": "PowerShell", "postgresql": "PostgreSQL",
            "postgres": "PostgreSQL", "mongodb": "MongoDB", "mysql": "MySQL",
            "mariadb": "MariaDB", "sqlite": "SQLite", "cockroachdb": "CockroachDB",
            "tidb": "TiDB", "yugabytedb": "YugabyteDB", "scylladb": "ScyllaDB",
            "duckdb": "DuckDB", "clickhouse": "ClickHouse", "dynamodb": "DynamoDB",
            "bigquery": "BigQuery", "chromadb": "ChromaDB", "timescaledb": "TimescaleDB",
            "influxdb": "InfluxDB", "pgvector": "pgvector", "pyspark": "PySpark",
            "nodejs": "Node.js", "node.js": "Node.js", "react.js": "React",
            "react": "React", "vue.js": "Vue.js", "vue": "Vue.js",
            "next.js": "Next.js", "nextjs": "Next.js", "nuxt.js": "Nuxt.js",
            "express.js": "Express.js", "nestjs": "NestJS", "fastapi": "FastAPI",
            "pytorch": "PyTorch", "tensorflow": "TensorFlow", "langchain": "LangChain",
            "langgraph": "LangGraph", "llamaindex": "LlamaIndex", "pydantic": "Pydantic",
            "sqlalchemy": "SQLAlchemy", "swiftui": "SwiftUI", "dotnet": ".NET",
            ".net": ".NET", "asp.net": "ASP.NET", "asp.net core": "ASP.NET Core",
            "opentelemetry": "OpenTelemetry", "opensearch": "OpenSearch",
            "openapi": "OpenAPI", "argocd": "ArgoCD", "fluxcd": "FluxCD",
            "opentofu": "OpenTofu", "sonarqube": "SonarQube", "datadog": "Datadog",
            "github": "GitHub", "gitlab": "GitLab", "rhel": "RHEL",
            "pl/sql": "PL/SQL", "t-sql": "T-SQL", "webassembly": "WebAssembly",
            "standard operating procedures": "SOP Documentation",
            "kpi reporting": "KPI Reporting", "salesforce crm": "Salesforce CRM",
            "pivottables": "PivotTables", "vlookup": "VLOOKUP",
        }
        
        for category, skills_list in TECH_SKILLS_TAXONOMY.items():
            for skill in skills_list:
                # 1. Strict validation for single-letter language 'c'
                if skill == "c":
                    is_c_match = False
                    if re.search(r"\bc\s*[/&,]\s*c\+\+|\bc\+\+\s*[/&,]\s*c\b", search_text, re.IGNORECASE):
                        is_c_match = True
                    elif re.search(r"\b(?:ansi\s+|embedded\s+)?c\s+(?:language|programming|code)\b|\bprogramming\s+in\s+c\b", search_text, re.IGNORECASE):
                        is_c_match = True
                    else:
                        for line in search_text.split("\n"):
                            line_clean = line.strip()
                            if re.search(r"\b(?:programming\s+languages?|languages?|tech\s+stack|technologies)\b", line_clean, re.IGNORECASE):
                                items = [re.sub(r"[^a-zA-Z0-9#+]", "", item.strip()).lower() for item in re.split(r"[,|/:]", line_clean)]
                                if "c" in items and "c++" not in items:
                                    is_c_match = True
                                    break
                    if not is_c_match:
                        continue

                # 2. Strict validation for 'java' (prevent matching JavaScript or Java Script)
                elif skill == "java":
                    java_pattern = r"(?<![a-zA-Z0-9_#+])java(?!\s*script|\s*-script|[a-zA-Z0-9_#+])"
                    if not re.search(java_pattern, search_text_lower):
                        continue

                # 3. Strict validation for single-letter language 'r'
                elif skill == "r":
                    is_r_match = False
                    if re.search(r"\br\s+(?:language|programming|code)\b|\bprogramming\s+in\s+r\b", search_text, re.IGNORECASE):
                        is_r_match = True
                    else:
                        for line in search_text.split("\n"):
                            line_clean = line.strip()
                            if re.search(r"\b(?:programming\s+languages?|languages?)\b", line_clean, re.IGNORECASE):
                                items = [re.sub(r"[^a-zA-Z0-9#+]", "", item.strip()).lower() for item in re.split(r"[,|/:]", line_clean)]
                                if "r" in items:
                                    is_r_match = True
                                    break
                    if not is_r_match:
                        continue

                # 4. Strict validation for 'go'
                elif skill == "go":
                    is_go_match = False
                    if re.search(r"\bgolang\b", search_text_lower):
                        is_go_match = True
                    elif re.search(r"\bgo\s+(?:language|programming|code)\b|\bprogramming\s+in\s+go\b", search_text_lower):
                        is_go_match = True
                    else:
                        for line in search_text.split("\n"):
                            line_clean = line.strip()
                            if re.search(r"\b(?:programming\s+languages?|languages?|tech\s+stack)\b", line_clean, re.IGNORECASE):
                                items = [re.sub(r"[^a-zA-Z0-9#+]", "", item.strip()).lower() for item in re.split(r"[,|/:]", line_clean)]
                                if "go" in items and "google" not in items:
                                    is_go_match = True
                                    break
                    if not is_go_match:
                        continue

                # Standard skill matching
                else:
                    pattern = r"(?<![a-zA-Z0-9_#+])" + re.escape(skill) + r"(?![a-zA-Z0-9_#+])"
                    if not re.search(pattern, search_text_lower):
                        continue

                if skill in SKILL_DISPLAY_OVERRIDES:
                    display_name = SKILL_DISPLAY_OVERRIDES[skill]
                elif len(skill) <= 3:
                    display_name = skill.upper()
                else:
                    display_name = skill.title()

                if display_name not in categorized[category]:
                    categorized[category].append(display_name)
                if display_name not in categorized["all_skills"]:
                    categorized["all_skills"].append(display_name)

        return CategorizedSkills(**categorized)

    @staticmethod
    def is_education_line(line: str) -> bool:
        """Check if a line contains educational degree, university, school or score markers."""
        edu_markers = [
            r"\bbachelor", r"\bmaster", r"\bb\.?tech\b", r"\bm\.?tech\b", r"\bb\.?e\b", r"\bm\.?e\b",
            r"\bb\.?s\b", r"\bm\.?s\b", r"\bb\.?sc\b", r"\bm\.?sc\b", r"\bb\.?b\.?a\b", r"\bm\.?b\.?a\b",
            r"\bb\.?com\b", r"\bm\.?com\b", r"\bb\.?a\b", r"\bm\.?a\b", r"\bbca\b", r"\bmca\b",
            r"\bphd\b", r"\bph\.?d\b", r"\bdiploma\b",
            r"\buniversity\b", r"\bcollege\b", r"\bschool\b", r"\binstitute\b", r"\bacademics?\b",
            r"\bcgpa\b", r"\bgpa\b", r"\bpercentage\b", r"\bmatriculation\b", r"\bhigher\s+secondary\b",
            r"\bsenior\s+secondary\b", r"\bsecondary\s+school\b", r"\bclass\s+(?:xii|x|12|10)\b",
            r"\bcbse\b", r"\bicse\b", r"\bdegree\b", r"\bintermediate\b", r"\bhsc\b", r"\bssc\b",
            r"\bcoursework\b", r"\bcurriculum\b", r"\bundergrad(?:uate)?\b", r"\bpostgrad(?:uate)?\b",
            r"\bdepartment\s+of\b", r"\bdept\.?\b", r"\bgraduation\b", r"\bgraduated\b",
            r"\bmajor\s+in\b", r"\bminor\s+in\b", r"\bpolytechnic\b"
        ]
        line_lower = line.lower()
        return any(re.search(pat, line_lower) for pat in edu_markers)

    @classmethod
    def is_education_context(cls, lines: List[str], idx: int) -> bool:
        """Check if a line or its surrounding lines (within 2 lines) indicate education."""
        start = max(0, idx - 2)
        end = min(len(lines), idx + 3)
        for j in range(start, end):
            if cls.is_education_line(lines[j]):
                return True
        return False

    @classmethod
    def split_sections(cls, text: str) -> Dict[str, List[str]]:
        """Segment resume into logical sections based on common headings."""
        section_patterns = {
            "education": r"^(?:education|educational|academics?|academic\s+(?:background|details|qualifications?|record|history)|qualifications?|degrees?|study|studies|scholastic)(?:\s*(?:&|and)\s*[a-z]+)?$",
            "experience": r"^(?:(?:work|professional|employment|job|industry|career|practical|corporate)\s+(?:experience|history|background|record)|experience|employment|work\s+history)(?:\s*(?:&|and)\s*[a-z]+)?$",
            "internships": r"^(?:internships?|internship\s+experience|industrial\s+training|trainee\s+experience)$",
            "projects": r"^(?:(?:academic|personal|key|selected|technical|capstone)?\s*projects?)$",
            "skills": r"^(?:(?:technical|core|key|professional|business)?\s*(?:skills|competencies|technologies|tools|proficiencies|areas\s+of\s+expertise))$",
            "certifications": r"^(?:certifications?|certificates?|licenses?|achievements?|awards?|honors?|leadership)(?:\s*(?:&|and)\s*(?:leadership|activities|awards|honors|training))?$",
            "summary": r"^(?:professional\s+summary|executive\s+summary|career\s+summary|career\s+objective|summary|objective|about\s+me|profile|highlights)$"
        }

        lines = [l.strip() for l in text.split("\n")]
        current_section = "general"
        sections: Dict[str, List[str]] = {
            "general": [], "education": [], "experience": [], "internships": [],
            "projects": [], "skills": [], "certifications": [], "summary": []
        }

        for line in lines:
            if not line:
                continue
            collapsed = cls._collapse_spaced_heading(line.strip(" :#=-_"))
            clean_line = collapsed.lower()
            matched_section = None
            if len(clean_line.split()) <= 5 and not line.endswith("."):
                for sec_name, pattern in section_patterns.items():
                    if re.match(pattern, clean_line, re.IGNORECASE):
                        matched_section = sec_name
                        break
            
            if matched_section:
                current_section = matched_section
            else:
                sections[current_section].append(line)

        return sections

    @classmethod
    def calculate_experience_and_seniority(cls, text: str, sections: Optional[Dict[str, List[str]]] = None) -> Tuple[float, str, List[WorkExperience]]:
        """
        Extract years of experience from professional experience/employment sections,
        accurately merging overlapping date intervals and preserving month precision.
        """
        now_dt = datetime.now()
        current_year = now_dt.year
        current_month = now_dt.month
        text_lower = text.lower()

        fresher_indicators = [
            r"\bfresher\b",
            r"\brecent\s+grad(?:uate)?\b",
            r"\bentry\s*[- ]?level\b",
            r"\bseeking\s+(?:an\s+)?(?:entry|internship|trainee|first\s+job)\b",
            r"\b0\s*(?:-\s*1)?\s*(?:years?|yrs?)(?:\s*of)?\s*experience\b",
            r"\bno\s+(?:prior\s+)?(?:work\s+)?experience\b",
            r"\bexpected\s+(?:graduation|completion)\b",
            r"\bgraduating\s+(?:in|by)\s+20\d{2}\b",
            r"\blooking\s+for\s+(?:an\s+)?(?:entry|internship|first\s+job)\b"
        ]
        is_explicit_fresher = any(re.search(pat, text_lower) for pat in fresher_indicators)

        if sections is None:
            sections = cls.split_sections(text)

        work_entries: List[Tuple[str, bool]] = []
        if sections.get("experience"):
            for l in sections["experience"]:
                work_entries.append((l, False))
        if sections.get("internships"):
            for l in sections["internships"]:
                work_entries.append((l, True))

        if not work_entries:
            exp_phrase = re.search(r"(?<!degree\s)(?<!bachelor\s)(?<!college\s)(\d{1,2})\+?\s*(?:years?|yrs?)(?:\s*of)?\s*experience", text, re.IGNORECASE)
            if exp_phrase and not is_explicit_fresher:
                years = float(exp_phrase.group(1))
                seniority = "Mid-Level Professional (3-6 yrs)" if years >= 3 else "Entry-Level (1-3 yrs)"
                return years, seniority, []
            return 0.0, "Fresher / Entry-Level (0 yrs)", []

        work_lines = [e[0] for e in work_entries]
        intervals: List[Tuple[int, int]] = []
        sample_experiences: List[WorkExperience] = []
        has_fulltime_role = False

        month_map = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12
        }

        span_pattern = re.compile(
            r"(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*)?((?:19|20)\d{2})\s*(?:-|–|—|to)\s*(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*)?((?:19|20)\d{2}|present|current)",
            re.IGNORECASE
        )

        for i, (line, from_intern_sec) in enumerate(work_entries):
            if cls.is_education_context(work_lines, i):
                continue

            match = span_pattern.search(line)
            if match:
                start_month_str, start_year_str, end_month_str, end_year_str = match.groups()
                start_y = int(start_year_str)
                is_present = end_year_str.lower() in ["present", "current"]
                end_y = current_year if is_present else int(end_year_str)

                surround_text = " ".join(work_lines[max(0, i-2):min(len(work_lines), i+3)])
                is_intern = from_intern_sec or bool(re.search(r"\b(?:intern|internship|trainee|apprentice|fellowship|volunteer)\b", surround_text, re.IGNORECASE))

                sm = month_map.get(start_month_str.lower()[:3], 1) if start_month_str else 1
                if is_present:
                    em = current_month
                elif end_month_str:
                    em = month_map.get(end_month_str.lower()[:3], 12)
                else:
                    em = 12 if not start_month_str else sm

                start_ym = start_y * 12 + (sm - 1)
                end_ym = max(start_ym + 1, end_y * 12 + (em - 1))
                total_months = max(1, end_ym - start_ym)
                duration_years = round(total_months / 12.0, 1)

                # Skip leaked academic degree spans only if the line explicitly names a degree/university
                if not from_intern_sec and (end_y - start_y) in [3, 4, 5]:
                    if any(re.search(pat, line.lower()) for pat in [r"\bbachelor", r"\bmaster", r"\bb\.?tech\b", r"\bb\.?b\.?a\b", r"\buniversity\b", r"\bcollege\b"]):
                        continue

                if is_intern:
                    role_years = round(min(duration_years, 0.5), 1)
                    end_ym = min(end_ym, start_ym + 6)
                else:
                    has_fulltime_role = True
                    role_years = max(0.1, round(duration_years, 1))

                intervals.append((start_ym, end_ym))

                # Extract clean role title when present on same line or previous line
                before_date = line[:match.start()].strip(" -–—|,")
                if before_date and len(before_date) >= 4:
                    role_title = re.split(r"\s*[—|]\s*", before_date)[0][:60]
                elif i > 0 and len(work_lines[i-1]) < 80 and not cls.is_education_line(work_lines[i-1]):
                    role_title = re.split(r"\s*[—|]\s*", work_lines[i-1])[0][:60]
                else:
                    role_title = line[:60]

                sample_experiences.append(WorkExperience(
                    title=role_title,
                    duration=match.group(0),
                    years=role_years,
                    description=line[:120]
                ))

        if not intervals or (not has_fulltime_role and is_explicit_fresher):
            if sample_experiences and any(e.years > 0 for e in sample_experiences):
                seniority = "Fresher (Internship Experience)"
            else:
                seniority = "Fresher / Entry-Level (0 yrs)"
            return 0.0, seniority, sample_experiences

        if not has_fulltime_role:
            return 0.0, "Fresher (Internship Experience)", sample_experiences

        # Merge overlapping date intervals so concurrent roles aren't double-counted
        # and sequential roles aren't unfairly discounted
        intervals.sort()
        merged: List[Tuple[int, int]] = []
        for s, e in intervals:
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))

        total_months_merged = sum(max(1, e - s) for s, e in merged)
        total_calculated_years = round(min(total_months_merged / 12.0, 35.0), 1)

        if total_calculated_years < 1.0:
            seniority = "Junior / Entry-Level (<1 yr)"
        elif total_calculated_years < 3.0:
            seniority = "Entry-Level (1-3 yrs)"
        elif total_calculated_years < 6.0:
            seniority = "Mid-Level Professional (3-6 yrs)"
        elif total_calculated_years < 10.0:
            seniority = "Senior Specialist (6-10 yrs)"
        elif total_calculated_years < 15.0:
            seniority = "Lead / Staff Architect (10-15 yrs)"
        else:
            seniority = "Principal / Executive Leadership (15+ yrs)"

        return total_calculated_years, seniority, sample_experiences

    @classmethod
    def extract_education(cls, text: str, sections: Dict[str, List[str]]) -> List[Education]:
        """Extract structured academic degrees, institutions, and graduation years."""
        education_list = []
        edu_lines = sections.get("education", [])
        if not edu_lines:
            edu_lines = [l for l in text.split("\n") if cls.is_education_line(l)]

        edu_markers_primary = [
            r"\bbachelor", r"\bmaster", r"\bb\.?tech\b", r"\bm\.?tech\b", r"\bb\.?e\b", r"\bm\.?e\b",
            r"\bb\.?s\b", r"\bm\.?s\b", r"\bb\.?sc\b", r"\bm\.?sc\b", r"\bb\.?b\.?a\b", r"\bm\.?b\.?a\b",
            r"\bb\.?com\b", r"\bm\.?com\b", r"\bb\.?a\b", r"\bm\.?a\b", r"\bbca\b", r"\bmca\b",
            r"\bphd\b", r"\bph\.?d\b", r"\bll\.?b\b", r"\bll\.?m\b", r"\bdiploma\b",
            r"\bclass\s+(?:xii|x|12|10)\b", r"\bsecondary\b"
        ]

        for line in edu_lines:
            clean = line.strip(" -*•")
            if not clean or ("cgpa" in clean.lower() and not any(re.search(pat, clean.lower()) for pat in edu_markers_primary)):
                continue

            yr_match = re.search(r"((?:19|20)\d{2}\s*(?:-|–|—|to)\s*(?:(?:19|20)\d{2}|present|current)|(?:19|20)\d{2})", clean, re.IGNORECASE)
            yr = yr_match.group(0) if yr_match else ""

            parts = [p.strip() for p in re.split(r"[|•—]", clean) if p.strip()]
            degree = ""
            institution = ""
            for part in parts:
                if any(re.search(pat, part, re.IGNORECASE) for pat in edu_markers_primary):
                    degree = part
                elif re.search(r"(?:university|college|institute|school|academy|campus|technol)", part, re.IGNORECASE):
                    institution = part

            if not degree and parts:
                degree = parts[0]
            if not institution and len(parts) > 1:
                institution = parts[1]

            if degree and len(degree) > 3:
                education_list.append(Education(
                    degree=degree[:70],
                    institution=institution[:70] if institution else "Accredited University / Institution",
                    year=yr if yr else "Graduated"
                ))
                if len(education_list) >= 3:
                    break

        return education_list

    @classmethod
    def extract_certifications(cls, text: str, sections: Dict[str, List[str]]) -> List[str]:
        """Extract professional licenses and certifications."""
        certs = []
        cert_lines = sections.get("certifications", [])
        for line in cert_lines:
            clean = line.strip(" -*•")
            if clean and len(clean) > 4 and len(clean) < 80:
                certs.append(clean)
                if len(certs) >= 4:
                    break

        # Check standard industry certifications if not in section
        common_certs = [
            "AWS Certified Solutions Architect", "AWS Certified Developer", "AWS Certified Cloud Practitioner",
            "Certified Kubernetes Administrator (CKA)", "Certified Kubernetes Application Developer (CKAD)",
            "HashiCorp Certified: Terraform Associate", "Google Cloud Certified Professional Cloud Architect",
            "Microsoft Certified: Azure Solutions Architect", "Certified Information Systems Security Professional (CISSP)",
            "CompTIA Security+", "CompTIA Network+", "Certified Scrum Master (CSM)", "Certified Scrum Product Owner (CSPO)",
            "PMP (Project Management Professional)"
        ]
        text_lower = text.lower()
        for c in common_certs:
            acronym = re.search(r"\(([^)]+)\)", c)
            acronym_str = acronym.group(1).lower() if acronym else ""
            c_clean = re.sub(r"\([^)]+\)", "", c).strip().lower()
            if (c_clean in text_lower or (acronym_str and f" {acronym_str} " in f" {text_lower} ")) and c not in certs:
                certs.append(c)
                if len(certs) >= 4:
                    break

        return certs

    @classmethod
    def parse(cls, raw_text: str) -> ParsedResume:
        """Parse raw resume text into a fully structured ParsedResume object."""
        sections = cls.split_sections(raw_text)
        contact = cls.extract_contact_info(raw_text)
        skills = cls.extract_skills(raw_text, sections=sections)
        total_years, seniority, experiences = cls.calculate_experience_and_seniority(raw_text, sections)

        # Extract Summary/Objective
        summary = ""
        if sections.get("summary"):
            summary = " ".join(sections["summary"][:4])
        else:
            summary_match = re.search(r"(?:summary|profile|about me|objective)[:\s\n]+([^\n]+(?:\n[^\n]+){1,4})", raw_text, re.IGNORECASE)
            if summary_match:
                summary = summary_match.group(1).strip()
            else:
                lines = [l.strip() for l in raw_text.split("\n") if len(l.strip()) > 30 and not cls.is_education_line(l)]
                summary = lines[0] if lines else "Candidate seeking career opportunities."

        education_list = cls.extract_education(raw_text, sections)
        certifications = cls.extract_certifications(raw_text, sections)

        return ParsedResume(
            full_name=contact["full_name"],
            email=contact["email"],
            phone=contact["phone"],
            links=contact["links"],
            summary=summary[:350],
            total_years_experience=total_years,
            seniority_level=seniority,
            skills=skills,
            experience=experiences,
            education=education_list,
            certifications=certifications,
            raw_text_preview=raw_text[:600] + ("..." if len(raw_text) > 600 else "")
        )
