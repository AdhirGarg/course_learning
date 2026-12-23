import json
import re
from urllib.parse import urlparse
from duckduckgo_search import DDGS
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver  import MCPServer 

mcp = MCPServer("CourseFinder")


def _detect_platform(url: str) -> str:
  domain = urlparse(url).netloc.lower().replace("www.", "")
  known = {
      "https://microsoft.com": "Microsoft Learn",
      "nptel.ac.in": "NPTEL",
      "onlinecourses.nptel.ac.in": "NPTEL",
      "udemy.com": "Udemy",
      "coursera.org": "Coursera",
      "edx.org": "edX",
      "youtube.com": "YouTube",
      "youtu.be": "YouTube",
      "freecodecamp.org": "freeCodeCamp",
      "udacity.com": "Udacity",
      "pluralsight.com": "Pluralsight",
      "kaggle.com": "Kaggle",
      "deeplearning.ai": "DeepLearning.AI",
  }
  for key, label in known.items():
    if key in domain:
      return label
  return domain.split(".")[0].capitalize() if domain else "Web"

PLATFORM_DOMAINS = {
    "nptel": "site:nptel.ac.in OR site:onlinecourses.nptel.ac.in",
    "coursera": "site:coursera.org/learn OR site:coursera.org/specializations",
    "udemy": "site:https://udemy.com",
    "edx": "site:edx.org/learn OR site:edx.org/course",
    "youtube": "site:https://youtube.com",
    "freecodecamp": "site:freecodecamp.org",
}

def _is_english_text(text: str) -> bool:
  """Filters out titles dominated by non-Latin scripts."""
  if not text:
    return False
  latin_chars = len(re.findall(r"[A-Za-z0-9\s\-_:|/().,&+#]", text))
  return (latin_chars / max(len(text), 1)) > 0.75

@mcp.tool()
def search_role_requirements(role: str) -> str:
  """Searches the web for key technical and leadership skills required for a target job role."""
  q = f'"{role}" job description required technical skills competencies'
  snippets = list()
  with DDGS() as ddgs:
    try:
      for r in ddgs.text(q, region="in-en", max_results=6):
        title = r.get("title", "")
        body = r.get("body", "")
        if body and _is_english_text(title):
          snippets.append(f"- {title}: {body}")
    except Exception as e:
      return f"Search error: {str(e)}"
  return "\n".join(snippets)[:1200] if snippets else "No web results found."


@mcp.tool()
async def search_microsoft_learn(topic: str) -> str:
  """Searches official Microsoft Learn documentation, training modules, and certifications."""
  async with streamable_http_client("https://microsoft.com") as (
      read,
      write,
      _,
  ):
    async with ClientSession(read, write) as session:
      await session.initialize()
      result = await session.call_tool(
          "microsoft_docs_search", arguments={"query": topic}
      )
      return "\n".join(
          block.text for block in result.content if hasattr(block, "text")
      )
    

@mcp.tool()
def search_courses(skill: str, platform: str = "all") -> str:
  """Searches for English online courses on a specific platform or across top platforms."""
  p_key = platform.strip().lower()

  if p_key in PLATFORM_DOMAINS:
    q = (
        f'{PLATFORM_DOMAINS[p_key]} "{skill}"'
        f"{' English' if p_key == 'youtube' else ''} -site:khanacademy.org"
    )
  elif p_key in ["all", "any", ""]:
    q = f'"{skill}" online course (Coursera OR Udemy OR NPTEL OR edX) -site:khanacademy.org'
  else:
    q = f'"{skill}" {platform} course -site:khanacademy.org'

  results = list()
  with DDGS() as ddgs:
    try:
      for r in ddgs.text(q, region="in-en", max_results=8):
        url = r.get("href", "")
        title = r.get("title", "")
        lower_url = url.lower()

        if (
            "khanacademy.org" in lower_url
            or "/results?" in lower_url
            or "/search?" in lower_url
            or not _is_english_text(title)
        ):
          continue

        results.append({
            "title": title,
            "url": url,
            "snippet": r.get("body", ""),
            "platform": _detect_platform(url),
        })
    except Exception as e:
      results.append({"error": str(e), "query": q})

  return json.dumps(results[:5], indent=2)

if __name__ == "__main__":
  mcp.run()
