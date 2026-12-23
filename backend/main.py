import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import traceback
from typing import List

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from ollama import AsyncClient
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "mcp_config.json"
OLLAMA_MODEL = "qwen2.5:1.5b"

ollama_client = AsyncClient()

@asynccontextmanager
async def lifespan(app: FastAPI):
  try:
    await ollama_client.chat(
        model=OLLAMA_MODEL,
        messages=[{"role": "user", "content": "hi"}],
        keep_alive="15m",
        options={"num_predict": 1, "num_ctx": 2048},
    )
  except Exception:
    pass
  yield

app = FastAPI(title="Resume Verifier & Course Recommender", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class CourseRequest(BaseModel):
  target_role: str = ""
  selected_topics: List[str]
  platforms: List[str] = ["all"]

def _extract_json(text: str) -> dict:
  cleaned = text.strip()
  if cleaned.startswith("```"):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)

  start = cleaned.find("{")
  if start != -1:
    cleaned = cleaned[start:]

  try:
    return json.loads(cleaned)
  except json.JSONDecodeError:
    repaired = cleaned.rstrip(", \n\r\t")
    if len(re.findall(r'(?<!\\)"', repaired)) % 2 == 1:
      repaired += '"'
    stack = list()
    in_str = False
    escape = False
    for ch in repaired:
      if escape:
        escape = False
        continue
      if ch == "\\":
        escape = True
        continue
      if ch == '"':
        in_str = not in_str
        continue
      if not in_str:
        if ch in "{[":
          stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack and stack.__getitem__(-1) == ch:
          stack.pop()
    repaired += "".join(reversed(stack))
    return json.loads(repaired)

def _compact_profile_json(parsed_raw: str) -> str:
  data = json.loads(parsed_raw)
  certs = data.get("certifications", "")

  if not certs and data.get("raw_text_fallback"):
    cert_lines = [
        line.strip()
        for line in data["raw_text_fallback"].splitlines()
        if any(
            k in line.lower()
            for k in (
                "certified",
                "certification",
                "certificate",
                "aws ",
                "azure ",
                "google cloud",
                "nptel",
                "coursera",
                "udemy",
            )
        )
    ]
    certs = "\n".join(cert_lines[:8])

  compact = {
      "intro": data.get("intro", "")[:200],
      "summary": data.get("summary", "")[:250],
      "experience": data.get("experience", "")[:550],
      "education": data.get("education", "")[:200],
      "certifications": certs[:400],
      "skills": (
          data.get("skills_list")[:15]
          if data.get("skills_list")
          else data.get("skills", "")[:250]
      ),
  }
  return json.dumps(compact, separators=(",", ":"))

async def _call_stdio_tool(script_rel_path: str, tool_name: str, args: dict) -> str:
  script_path = str(BASE_DIR / script_rel_path)
  params = StdioServerParameters(command=sys.executable, args=[script_path])
  async with stdio_client(params) as (read, write):
    async with ClientSession(read, write) as session:
      await session.initialize()
      res = await session.call_tool(tool_name, arguments=args)
      return "\n".join(b.text for b in res.content if hasattr(b, "text"))

async def _call_http_tool(url: str, tool_name: str, args: dict) -> str:
  async with streamable_http_client(url) as (read, write):
    async with ClientSession(read, write) as session:
      await session.initialize()
      res = await session.call_tool(tool_name, arguments=args)
      return "\n".join(b.text for b in res.content if hasattr(b, "text"))

PLACEHOLDER_TERMS = {
    "skill1",
    "skill2",
    "missing_skill_1",
    "missing_skill_2",
    "missing_skill_3",
    "certification 1",
    "certification 2",
    "none",
    "n/a",
    "na",
    "placeholder",
    "unknown",
}

def _clean_list(items) -> list:
  if not isinstance(items, list):
    return list()
  cleaned = list()
  for x in items:
    val = str(x).strip()
    if val and val.lower() not in PLACEHOLDER_TERMS and not val.lower().startswith("missing_skill"):
      cleaned.append(val)
  return cleaned

@app.post("/analyze-profile")
async def analyze_profile(
    file: UploadFile = File(...),
    target_role: str = Form(""),
):
  if not file.filename.lower().endswith(".pdf"):
    raise HTTPException(status_code=400, detail="Only PDF files are supported.")

  tmp_dir = tempfile.mkdtemp()
  tmp_pdf_path = os.path.join(tmp_dir, file.filename)
  with open(tmp_pdf_path, "wb") as buffer:
    shutil.copyfileobj(file.file, buffer)

  async def event_stream():
    try:
      yield json.dumps({"status": "Step 1/4: Parsing PDF sections via MCP...", "log": f"[profile-parser] Reading {file.filename}"}) + "\n"

      with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        servers_cfg = json.load(f)["mcpServers"]

      parser_script = servers_cfg["profile-parser"]["args"].__getitem__(0)
      parsed_raw = await _call_stdio_tool(
          parser_script, "parse_pdf_profile", {"file_path": tmp_pdf_path}
      )
      yield json.dumps({"log": f"[profile-parser] Extracted {len(parsed_raw)} chars"}) + "\n"

      parsed_dict = json.loads(parsed_raw)
      pdf_certs = _extract_pdf_certifications(parsed_dict)

      compact_profile = _compact_profile_json(parsed_raw)
      clean_role = target_role.strip()
      market_context = ""

      # Search web for target role skills if Target Goal is specified
      if clean_role and "course-finder" in servers_cfg:
        yield json.dumps({
            "status": f"Step 2/4: Searching industry skills for '{clean_role}'...",
            "log": f"[course-finder] Searching market skill requirements for '{clean_role}'"
        }) + "\n"
        cf_script = servers_cfg["course-finder"]["args"].__getitem__(0)
        role_reqs = await _call_stdio_tool(
            cf_script, "search_role_requirements", {"role": clean_role}
        )
        print(f"\n--- [Target Role Web Search: {clean_role}] ---\n{role_reqs}\n")
        yield json.dumps({"log": f"[course-finder] Role requirements fetched ({len(role_reqs)} chars)"}) + "\n"
        market_context = f"\nIndustry Requirements for '{clean_role}':\n{role_reqs[:900]}\n"

      role_goal = clean_role or "General Career Growth"
      yield json.dumps({
          "status": f"Step 3/4: Comparing current skills vs target goal with {OLLAMA_MODEL}...",
          "log": f"[Ollama] Streaming skill-gap analysis with {OLLAMA_MODEL}..."
      }) + "\n"

      prompt = f"""Target Goal: {role_goal}
Candidate Resume: {compact_profile}
{market_context}
Compare the Candidate Resume against the Target Goal and Industry Requirements.
Return ONLY valid JSON with these exact keys (use real values from the resume/search, never dummy text; return [] for suggested_gaps if the candidate already meets all requirements):
{{
  "candidate_summary": "1-2 sentence summary of background and fit for {role_goal}",
  "verified_skills": [],
  "certifications": [],
  "experience_verification": "1-2 sentence assessment of work history and education",
  "suggested_gaps": []
}}"""

      stream = await ollama_client.chat(
          model=OLLAMA_MODEL,
          messages=[
              {"role": "system", "content": "Output valid JSON only. Never output placeholder names."},
              {"role": "user", "content": prompt},
          ],
          stream=True,
          keep_alive="15m",
          options={"temperature": 0.2, "num_ctx": 2560, "num_predict": 350},
      )

      full_text = ""
      async for part in stream:
        token = part.message.content or ""
        if token:
          full_text += token
          yield json.dumps({"chunk": token}) + "\n"

      yield json.dumps({"status": "Step 4/4: Finalizing verified profile...", "log": "[Ollama] Stream complete."}) + "\n"
      result = _extract_json(full_text)

      # Sanitize lists and apply "Leadership" fallback if no skill gaps exist
      result["verified_skills"] = _clean_list(result.get("verified_skills"))
      llm_certs = _clean_list(result.get("certifications"))
      # Merge deterministic PDF certifications with any LLM-extracted ones
      merged_certs = list(dict.fromkeys(pdf_certs + llm_certs))
      result["certifications"] = merged_certs

      gaps = _clean_list(result.get("suggested_gaps"))
      result["suggested_gaps"] = gaps if gaps else ["Leadership"]

      yield json.dumps({"done": True, "result": result}) + "\n"

    except Exception as e:
      traceback.print_exc()
      yield json.dumps({"error": str(e), "log": f"[ERROR] {str(e)}"}) + "\n"
    finally:
      shutil.rmtree(tmp_dir, ignore_errors=True)

  return StreamingResponse(event_stream(), media_type="application/x-ndjson")

def _extract_pdf_certifications(parsed_data: dict) -> list:
  """Deterministically extracts certification lines from parsed PDF sections or raw text."""
  raw_certs = parsed_data.get("certifications", "")
  if raw_certs:
    lines = [
        line.strip("•-· \t")
        for line in raw_certs.splitlines()
        if len(line.strip("•-· \t")) > 2
    ]
    if lines:
      return lines[:10]

  # Fallback scan across raw_text_fallback for LinkedIn sidebar certifications
  fallback = parsed_data.get("raw_text_fallback", "")
  if not fallback:
    return list()

  cert_keywords = (
      "certified",
      "certification",
      "certificate",
      "aws ",
      "azure ",
      "google cloud",
      "gcp",
      "nptel",
      "coursera",
      "udemy",
      "scrum",
      "pmp",
      "itil",
      "cisco",
      "ccna",
      "cka",
      "ckad",
      "databricks",
      "snowflake",
  )
  found = list()
  for line in fallback.splitlines():
    clean = line.strip("•-· \t")
    if 4 <= len(clean) <= 100 and any(k in clean.lower() for k in cert_keywords):
      if clean not in found:
        found.append(clean)
  return found[:10]

def _parse_mcp_courses(raw_text: str, topic: str, default_platform: str = "Web") -> list:
  courses = list()
  try:
    parsed = json.loads(raw_text)
    items = parsed.get("results", parsed) if isinstance(parsed, dict) else parsed
    if isinstance(items, list):
      for item in items:
        url = item.get("url") or item.get("contentUrl") or ""
        if not url or "khanacademy.org" in url.lower():
          continue
        snippet = item.get("snippet") or item.get("content") or ""
        courses.append({
            "title": item.get("title", "Course / Module"),
            "platform": "Microsoft Learn" if "https://microsoft.com" in url.lower() else item.get("platform", default_platform),
            "url": url,
            "reason": snippet[:150].strip() or f"Recommended for learning {topic}.",
        })
      return courses
  except json.JSONDecodeError:
    pass
  return courses
@app.post("/recommend-courses")
async def recommend_courses(req: CourseRequest):
  if not req.selected_topics:
    raise HTTPException(
        status_code=400, detail="Select at least one skill or topic."
    )

  try:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
      servers_cfg = json.load(f)["mcpServers"]

    topics = req.selected_topics[:4]
    platforms = (
        req.platforms
        if req.platforms and req.platforms != ["all"]
        else ["Microsoft Learn", "NPTEL", "Coursera", "Udemy"]
    )
    tasks = list()
    task_meta = list()
    logs = list()

    ms_cfg = servers_cfg.get("microsoft-learn")
    cf_cfg = servers_cfg.get("course-finder")

    for topic in topics:
      for plat in platforms:
        if (
            plat.lower() == "microsoft learn"
            and ms_cfg
            and ms_cfg.get("url")
        ):
          ms_url = ms_cfg["url"]
          logs.append(f"[microsoft-learn] Querying '{topic}'")
          tasks.append(
              _call_http_tool(
                  ms_url, "microsoft_docs_search", {"query": topic}
              )
          )
          task_meta.append((topic, "Microsoft Learn", "microsoft-learn"))
        elif cf_cfg and cf_cfg.get("args"):
          cf_script = cf_cfg["args"].__getitem__(0)
          logs.append(f"[course-finder:{plat}] Querying '{topic}'")
          tasks.append(
              _call_stdio_tool(
                  cf_script,
                  "search_courses",
                  {"skill": topic, "platform": plat},
              )
          )
          task_meta.append((topic, plat, f"course-finder:{plat}"))

    raw_outputs = await asyncio.gather(*tasks, return_exceptions=True)

    # Nested structure: { topic: { platform_name: [courses...] } }
    courses_by_topic = {
        topic: {plat: list() for plat in platforms} for topic in topics
    }
    seen_urls = set()

    for (topic, plat, source_server), item in zip(task_meta, raw_outputs):
      if isinstance(item, Exception):
        err_msg = f"[{source_server} ERROR for '{topic}'] {item}"
        print(err_msg)
        logs.append(err_msg)
        continue

      preview = (item or "")[:300].replace("\n", " ")
      log_entry = (
          f"[{source_server} OK for '{topic}'] {len(item or '')} chars:"
          f" {preview}..."
      )
      print(log_entry)
      logs.append(log_entry)

      for c in _parse_mcp_courses(item or "", topic, default_platform=plat):
        if c["url"] not in seen_urls:
          seen_urls.add(c["url"])
          courses_by_topic[topic][plat].append(c)

    return {
        "courses_by_topic": courses_by_topic,
        "logs": logs,
    }

  except HTTPException:
    raise
  except Exception as e:
    traceback.print_exc()
    raise HTTPException(status_code=500, detail=str(e))
