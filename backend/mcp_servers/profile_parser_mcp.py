import json
import os
import re
import pymupdf  # PyMuPDF
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("ProfileParserMCP")

# Common section headers across LinkedIn PDF exports and standard resumes
SECTION_PATTERNS = {
    "summary": r"^(summary|about|profile|professional summary|objective)$",
    "experience": (
        r"^(experience|work experience|employment|employment history|work"
        r" history|professional experience)$"
    ),
    "education": r"^(education|academic background|qualifications)$",
    "certifications": (
        r"^(certifications|licenses & certifications|licenses and"
        r" certifications|certificates|credentials)$"
    ),
    "skills": (
        r"^(skills|top skills|technical skills|core competencies|key"
        r" skills|technologies)$"
    ),
    "other": (
        r"^(projects|honors-awards|honors & awards|publications|languages|volunteer"
        r" experience|courses)$"
    ),
}


def _extract_ordered_text(file_path: str) -> str:
  """Extracts text from PDF using block sorting to handle multi-column layouts."""
  doc = pymupdf.open(file_path)
  full_text = []

  for page in doc:
    # Sort blocks top-to-bottom, left-to-right to keep sections intact
    blocks = page.get_text("blocks")
    blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
    for block in blocks:
      # block[6] == 0 indicates a text block (ignores images)
      if block[6] == 0:
        clean_block = block[4].strip()
        if clean_block:
          full_text.append(clean_block)

  doc.close()
  return "\n".join(full_text)


def _segment_profile(raw_text: str) -> dict:
  """Splits extracted text into intro, summary, experience, education, certifications, and skills."""
  sections = {
      "intro": [],
      "summary": [],
      "experience": [],
      "education": [],
      "certifications": [],
      "skills": [],
      "other": [],
  }

  current_section = "intro"
  lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

  for line in lines:
    # Remove trailing colons or decorative characters for header matching
    normalized = re.sub(r"[:\-•|]+$", "", line).strip().lower()

    matched_section = None
    # Only treat short lines (< 45 chars) as potential section headers
    if len(normalized) < 45:
      for section_name, pattern in SECTION_PATTERNS.items():
        if re.match(pattern, normalized):
          matched_section = section_name
          break

    if matched_section:
      current_section = matched_section
    else:
      sections[current_section].append(line)

  # Join lines into clean strings (and split skills into a list if comma/bullet separated)
  structured = {
      key: "\n".join(lines_list)
      for key, lines_list in sections.items()
      if key != "other"
  }

  # Clean up skills into an array of individual skills if possible
  raw_skills = structured.get("skills", "")
  if raw_skills:
    skill_items = [
        s.strip("•-· \t")
        for s in re.split(r"[\n,|•·]+", raw_skills)
        if s.strip("•-· \t")
    ]
    structured["skills_list"] = skill_items
  else:
    structured["skills_list"] = []

  return structured


@mcp.tool()
def parse_pdf_profile(file_path: str) -> str:
  """Parses a resume or LinkedIn profile PDF into structured sections:

  intro, summary, experience, education, certifications, and skills.

  Args:
      file_path: Absolute or relative path to the PDF file.
  """
  if not os.path.exists(file_path):
    return json.dumps({"error": f"File not found at {file_path}"})

  try:
    raw_text = _extract_ordered_text(file_path)
    if not raw_text.strip():
      return json.dumps(
          {"error": "No readable text found. The PDF may be a scanned image."}
      )

    parsed_data = _segment_profile(raw_text)
    parsed_data["raw_text_fallback"] = raw_text  # Helpful if custom headers were used
    return json.dumps(parsed_data, indent=2)

  except Exception as e:
    return json.dumps({"error": f"Failed to parse PDF: {str(e)}"})


if __name__ == "__main__":
  mcp.run()
