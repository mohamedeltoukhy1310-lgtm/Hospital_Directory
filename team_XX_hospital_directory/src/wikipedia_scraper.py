"""Parse the saved Wikipedia 'List of hospitals in Egypt' HTML (the page is downloaded once, by wikipedia_stage.fetch_snapshot).

Each bullet becomes one row that keeps the heading it sits under (city_or_group, subsection), so the city of a
hospital is never lost even though the list is grouped under headings.
"""
import re
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup


NON_FACILITY_SECTIONS = {"references", "external links", "see also", "notes", "further reading", "bibliography"}
NON_FACILITY_BOXES = re.compile(r"navbox|reflist|references|catlinks|mw-references|sistersitebox|portal", re.I)


def scrape_hospitals(html):
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one("#mw-content-text") or soup
    records = []
    current_city = ""
    current_subsection = ""
    skipping = False          # True after a References / See also / External links heading: no hospitals below it
    for node in content.find_all(["h2", "h3", "h4", "ul", "ol"]):
        if node.name in ("h2", "h3", "h4"):
            heading = node.get_text(" ", strip=True)
            heading = heading.replace("[edit]", "").strip()
            if not heading:
                continue
            if heading.lower() in NON_FACILITY_SECTIONS:
                if node.name == "h2":
                    skipping = True
                continue
            if node.name == "h2":
                skipping = False
                current_city = heading
                current_subsection = ""
            else:
                current_subsection = heading
        else:
            # skip lists below References/See also and navigation boxes, footnote lists and category links (not hospitals)
            if skipping or node.find_parent(class_=NON_FACILITY_BOXES) is not None:
                continue
            for li in node.find_all("li", recursive=False):
                name = li.get_text(" ", strip=True)
                if not name:
                    continue
                links = li.find_all("a", href=True)
                href = links[0]["href"] if links else ""
                # Avoid treating citation-only/list-control entries as facilities.
                if name.lower() in {"edit", "references"}:
                    continue
                records.append({
                    "hospital_name": name,
                    "city_or_group": current_city,
                    "subsection": current_subsection,
                    "wikipedia_url": urljoin("https://en.wikipedia.org", href) if href else "",
                    "source": "Wikipedia",
                })
    df = pd.DataFrame(records)
    if not df.empty:
        df = df.drop_duplicates(subset=["hospital_name", "city_or_group", "subsection"]).reset_index(drop=True)
    return df
