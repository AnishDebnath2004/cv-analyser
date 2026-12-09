import os
import sys
import logging
from typing import List, Dict, Any, Optional
import httpx

# Ensure both current directory and parent directory are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_current_dir)
if _current_dir not in sys.path:
    sys.path.insert(0, _current_dir)
if _parent_dir not in sys.path:
    sys.path.insert(0, _parent_dir)

try:
    from backend.onet_taxonomy import ONET_OCCUPATIONS, get_occupation_by_code, search_local_occupations
except ImportError:
    from onet_taxonomy import ONET_OCCUPATIONS, get_occupation_by_code, search_local_occupations

logger = logging.getLogger("onet_service")


class ONetService:
    def __init__(self, api_key: Optional[str] = None, username: Optional[str] = None, password: Optional[str] = None, version: str = "v2"):
        self.api_key = api_key or os.getenv("ONET_API_KEY", "").strip()
        self.username = username or os.getenv("ONET_USERNAME", "").strip()
        self.password = password or os.getenv("ONET_PASSWORD", "").strip()
        self.version = version or os.getenv("ONET_API_VERSION", "v2").strip()
        
        # Base URLs for O*NET Web Services
        self.v2_base_url = "https://api-v2.onetcenter.org"
        self.v1_base_url = "https://services.onetcenter.org/ws"

    def has_credentials(self) -> bool:
        """Check if any valid credential configuration exists."""
        if self.version == "v2" and self.api_key:
            return True
        if self.version == "v1.9" and self.username and self.password:
            return True
        # If API key is provided, assume v2
        if self.api_key:
            return True
        return False

    def _get_headers_and_auth(self):
        """Prepare headers and HTTP Basic auth depending on version."""
        headers = {
            "Accept": "application/json",
            "User-Agent": "AI-CV-Analyzer/1.0"
        }
        auth = None
        
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        elif self.username and self.password:
            auth = (self.username, self.password)
            
        return headers, auth

    async def test_connection(self) -> Dict[str, Any]:
        """Test the live O*NET Web Services API connection."""
        if not self.has_credentials():
            return {
                "success": False,
                "mode": "offline",
                "message": "No O*NET credentials provided. Operating in Offline High-Fidelity Knowledge Base mode."
            }

        headers, auth = self._get_headers_and_auth()
        url = f"{self.v2_base_url}/v1.0/mnm/search?keyword=software" if self.version == "v2" else f"{self.v1_base_url}/mnm/search?keyword=software"
        
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, headers=headers, auth=auth)
                if resp.status_code == 200:
                    data = resp.json()
                    return {
                        "success": True,
                        "mode": "live",
                        "status_code": resp.status_code,
                        "message": "Connected to O*NET Web Services API successfully!",
                        "sample_count": len(data.get("career", data.get("occupation", [])))
                    }
                else:
                    return {
                        "success": False,
                        "mode": "fallback",
                        "status_code": resp.status_code,
                        "message": f"O*NET API responded with HTTP {resp.status_code}: {resp.text[:150]}"
                    }
        except Exception as e:
            logger.warning(f"O*NET connection test failed: {e}")
            return {
                "success": False,
                "mode": "fallback",
                "message": f"Network or connection error to O*NET API: {str(e)}"
            }

    async def search_occupations(self, keyword: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Search for occupations using live O*NET API if credentials exist,
        otherwise use the local comprehensive taxonomy.
        """
        if not self.has_credentials():
            return search_local_occupations(keyword, limit=limit)

        headers, auth = self._get_headers_and_auth()
        url = f"{self.v2_base_url}/v1.0/mnm/search" if self.version == "v2" else f"{self.v1_base_url}/mnm/search"
        params = {"keyword": keyword, "end": limit}

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, headers=headers, auth=auth, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    careers = data.get("career", data.get("occupation", []))
                    if not careers and isinstance(data, dict):
                        careers = data.get("careers", {}).get("career", [])
                        
                    formatted_results = []
                    for c in careers[:limit]:
                        code = c.get("code", "")
                        # Try to augment with rich local database
                        local_match = get_occupation_by_code(code)
                        if local_match:
                            formatted_results.append(local_match)
                        else:
                            formatted_results.append({
                                "soc_code": code,
                                "title": c.get("title", "Occupation"),
                                "description": c.get("description", c.get("tags", {}).get("bright_outlook", "Standard occupational profile")),
                                "bright_outlook": bool(c.get("tags", {}).get("bright_outlook")),
                                "bright_outlook_category": "Bright Outlook" if c.get("tags", {}).get("bright_outlook") else None,
                                "job_zone": 4,
                                "job_zone_title": "Considerable Preparation",
                                "median_annual_salary": "$105,000",
                                "sample_titles": [c.get("title", "")],
                                "core_tasks": ["Execute specialized occupational responsibilities."],
                                "knowledge": ["Information Technology", "Computers and Electronics"],
                                "skills": ["Critical Thinking", "Complex Problem Solving", "Systems Analysis"],
                                "tools_and_technology": [keyword.capitalize()]
                            })
                    if formatted_results:
                        return formatted_results
        except Exception as e:
            logger.warning(f"Error fetching live O*NET search: {e}. Falling back to curated taxonomy.")

        # Fallback to local taxonomy
        return search_local_occupations(keyword, limit=limit)

    async def get_occupation_details(self, soc_code: str) -> Optional[Dict[str, Any]]:
        """
        Get full details for an occupation by SOC code.
        """
        local_occ = get_occupation_by_code(soc_code)
        
        # If we don't have credentials, return local data
        if not self.has_credentials():
            return local_occ

        # If live credentials exist, try to query live O*NET details
        headers, auth = self._get_headers_and_auth()
        url = f"{self.v2_base_url}/v1.0/online/occupations/{soc_code}/summary" if self.version == "v2" else f"{self.v1_base_url}/online/occupations/{soc_code}/summary"

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, headers=headers, auth=auth)
                if resp.status_code == 200:
                    data = resp.json()
                    # Merge live data into local or base model
                    title = data.get("title", local_occ["title"] if local_occ else "Occupation")
                    desc = data.get("description", local_occ["description"] if local_occ else "")
                    
                    merged = dict(local_occ) if local_occ else {
                        "soc_code": soc_code,
                        "title": title,
                        "description": desc,
                        "bright_outlook": True,
                        "bright_outlook_category": "Bright Outlook",
                        "job_zone": 4,
                        "job_zone_title": "Considerable Preparation",
                        "median_annual_salary": "$110,000",
                        "sample_titles": [],
                        "core_tasks": [],
                        "knowledge": [],
                        "skills": [],
                        "tools_and_technology": []
                    }
                    merged["title"] = title
                    merged["description"] = desc
                    return merged
        except Exception as e:
            logger.warning(f"Live O*NET details lookup failed: {e}. Returning local profile.")

        return local_occ

    async def get_occupation_skills(self, soc_code: str) -> Optional[Dict[str, Any]]:
        """Retrieve required skills for an occupation (live O*NET API with local taxonomy fallback)."""
        local_occ = get_occupation_by_code(soc_code)
        if self.has_credentials():
            headers, auth = self._get_headers_and_auth()
            url = (
                f"{self.v2_base_url}/v1.0/online/occupations/{soc_code}/summary/skills"
                if self.version == "v2"
                else f"{self.v1_base_url}/online/occupations/{soc_code}/summary/skills"
            )
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, headers=headers, auth=auth)
                    if resp.status_code == 200:
                        data = resp.json()
                        elements = data.get("element", data.get("skill", []))
                        skills = [e.get("name") for e in elements if isinstance(e, dict) and e.get("name")]
                        if skills:
                            return {
                                "soc_code": soc_code,
                                "title": local_occ["title"] if local_occ else data.get("title", soc_code),
                                "skills": skills,
                                "source": "O*NET Live API",
                            }
            except Exception as e:
                logger.warning(f"Live O*NET skills lookup failed: {e}")

        if not local_occ:
            return None
        return {
            "soc_code": local_occ["soc_code"],
            "title": local_occ["title"],
            "skills": local_occ.get("skills", []),
            "source": "O*NET Curated Taxonomy",
        }

    async def get_occupation_knowledge(self, soc_code: str) -> Optional[Dict[str, Any]]:
        """Retrieve knowledge domains for an occupation (live O*NET API with local taxonomy fallback)."""
        local_occ = get_occupation_by_code(soc_code)
        if self.has_credentials():
            headers, auth = self._get_headers_and_auth()
            url = (
                f"{self.v2_base_url}/v1.0/online/occupations/{soc_code}/summary/knowledge"
                if self.version == "v2"
                else f"{self.v1_base_url}/online/occupations/{soc_code}/summary/knowledge"
            )
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, headers=headers, auth=auth)
                    if resp.status_code == 200:
                        data = resp.json()
                        elements = data.get("element", data.get("knowledge", []))
                        knowledge = [e.get("name") for e in elements if isinstance(e, dict) and e.get("name")]
                        if knowledge:
                            return {
                                "soc_code": soc_code,
                                "title": local_occ["title"] if local_occ else data.get("title", soc_code),
                                "knowledge": knowledge,
                                "source": "O*NET Live API",
                            }
            except Exception as e:
                logger.warning(f"Live O*NET knowledge lookup failed: {e}")

        if not local_occ:
            return None
        return {
            "soc_code": local_occ["soc_code"],
            "title": local_occ["title"],
            "knowledge": local_occ.get("knowledge", []),
            "source": "O*NET Curated Taxonomy",
        }

    async def get_occupation_technology(self, soc_code: str) -> Optional[Dict[str, Any]]:
        """Retrieve technology & software tools for an occupation (live O*NET API with local fallback)."""
        local_occ = get_occupation_by_code(soc_code)
        if self.has_credentials():
            headers, auth = self._get_headers_and_auth()
            url = (
                f"{self.v2_base_url}/v1.0/online/occupations/{soc_code}/summary/technology_skills"
                if self.version == "v2"
                else f"{self.v1_base_url}/online/occupations/{soc_code}/summary/technology_skills"
            )
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, headers=headers, auth=auth)
                    if resp.status_code == 200:
                        data = resp.json()
                        categories = data.get("category", [])
                        tools: List[str] = []
                        for cat in categories:
                            for ex in cat.get("example", []):
                                name = ex.get("name") if isinstance(ex, dict) else ex
                                if name and name not in tools:
                                    tools.append(name)
                        if tools:
                            return {
                                "soc_code": soc_code,
                                "title": local_occ["title"] if local_occ else soc_code,
                                "tools_and_technology": tools,
                                "source": "O*NET Live API",
                            }
            except Exception as e:
                logger.warning(f"Live O*NET technology lookup failed: {e}")

        if not local_occ:
            return None
        return {
            "soc_code": local_occ["soc_code"],
            "title": local_occ["title"],
            "tools_and_technology": local_occ.get("tools_and_technology", []),
            "source": "O*NET Curated Taxonomy",
        }

    def get_hot_technologies(self) -> Dict[str, Any]:
        """Aggregate high-demand hot technologies across the O*NET taxonomy catalog."""
        tech_map: Dict[str, Dict[str, Any]] = {}
        for occ in ONET_OCCUPATIONS:
            is_bright = bool(occ.get("bright_outlook"))
            for tool in occ.get("tools_and_technology", []):
                entry = tech_map.setdefault(
                    tool,
                    {"name": tool, "occupation_count": 0, "bright_outlook_count": 0, "occupations": []},
                )
                entry["occupation_count"] += 1
                if is_bright:
                    entry["bright_outlook_count"] += 1
                entry["occupations"].append({"soc_code": occ["soc_code"], "title": occ["title"]})

        ranked = sorted(
            tech_map.values(),
            key=lambda item: (item["bright_outlook_count"], item["occupation_count"], item["name"]),
            reverse=True,
        )
        return {
            "count": len(ranked),
            "hot_technologies": ranked,
        }

    def get_all_catalog(self) -> List[Dict[str, Any]]:
        """Return the complete O*NET occupation catalog."""
        return ONET_OCCUPATIONS
