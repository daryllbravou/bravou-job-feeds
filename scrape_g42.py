import requests
import json
import re
import time
import xml.etree.ElementTree as ET

from pathlib import Path
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser

BASE = "https://careers.g42.ai"
API = BASE + "/widgets"

session = requests.Session()
session.headers.update({
    "User-Agent": "BravouJobFeeds/1.0",
    "Accept": "*/*"
})


def get_field(data, *keys):
    for key in keys:
        value = data.get(key)

        if isinstance(value, str) and value.strip():
            return value.strip()

        if isinstance(value, (int, float)):
            return str(value)

    return ""


class JobPageParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.in_json = False
        self.json_buffer = ""
        self.json_blocks = []
        self.in_hidden = False
        self.text_parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag in ("script", "style"):
            self.in_hidden = True

        if tag == "script":
            if attrs.get("type") == "application/ld+json":
                self.in_json = True
                self.json_buffer = ""

    def handle_endtag(self, tag):

        if tag == "script" and self.in_json:
            self.json_blocks.append(self.json_buffer)
            self.in_json = False

        if tag in ("script", "style"):
            self.in_hidden = False

    def handle_data(self, data):

        if self.in_json:
            self.json_buffer += data

        elif not self.in_hidden:
            if data.strip():
                self.text_parts.append(data.strip())


def find_job_posting(data):

    if isinstance(data, list):
        for item in data:
            result = find_job_posting(item)

            if result:
                return result

    if isinstance(data, dict):

        job_type = data.get("@type", [])

        if isinstance(job_type, str):
            job_type = [job_type]

        if "JobPosting" in job_type:
            return data

        for value in data.values():
            if isinstance(value, (dict, list)):
                result = find_job_posting(value)

                if result:
                    return result

    return None


def get_job_details(url, title):

    response = session.get(url, timeout=45)
    response.raise_for_status()

    parser = JobPageParser()
    parser.feed(response.text)

    for block in parser.json_blocks:

        try:
            data = json.loads(block)
            posting = find_job_posting(data)

            if posting:
                description = posting.get(
                    "description", ""
                )

                page_title = posting.get(
                    "title", ""
                )

                if (
                    page_title
                    and page_title.strip().casefold()
                    != title.strip().casefold()
                ):
                    continue

                if isinstance(description, str):
                    if len(description.strip()) > 100:
                        return unescape(description)

        except (ValueError, TypeError):
            continue

    text = "\n".join(parser.text_parts)

    if title.casefold() not in text.casefold():
        raise RuntimeError(
            "Job page title could not be verified"
        )

    pattern = re.compile(
        r"^(Overview|Responsibilities|"
        r"Job Description|Qualifications)\s*:?\s*$",
        re.IGNORECASE | re.MULTILINE
    )

    matches = list(pattern.finditer(text))

    if matches:

        description = text[matches[0].start():]

        description = re.split(
            r"\n(?:Apply Now|Similar Jobs|"
            r"Related Jobs|Share This Job|"
            r"Get notified for similar jobs|"
            r"Privacy Policy)\s*(?:\n|$)",
            description,
            maxsplit=1,
            flags=re.IGNORECASE
        )[0]

        if len(description.strip()) > 100:
            return description.strip()

    raise RuntimeError(
        "Full job description could not be extracted"
    )


print("Starting Bravou G42 scraper...")

jobs = []
offset = 0
page_size = 100
total = None

while True:

    response = session.post(
        API,
        json={
            "ddoKey": "refineSearch",
            "jobs": True,
            "from": offset,
            "size": page_size,
            "sort": {
                "order": "desc",
                "field": "dateCreated"
            }
        },
        timeout=60
    )

    response.raise_for_status()

    result = response.json()["refineSearch"]

    batch = result["data"]["jobs"]
    total = int(result["totalHits"])

    if not batch:
        break

    jobs.extend(batch)
    offset += len(batch)

    print(f"Retrieved {offset} of {total} jobs")

    if offset >= total:
        break

    time.sleep(1)


if not jobs:
    raise RuntimeError(
        "No jobs returned. Previous feed preserved."
    )

if len(jobs) < total:
    raise RuntimeError(
        "Incomplete job list. Previous feed preserved."
    )


root = ET.Element("jobs")

root.set(
    "generated_at",
    datetime.now(timezone.utc).isoformat()
)

seen = set()
errors = []

for job in jobs:

    job_id = get_field(job, "jobId", "reqId")
    title = get_field(job, "title")

    company = get_field(
        job,
        "brand",
        "businessUnit"
    ) or "G42"

    city = get_field(job, "city")
    state = get_field(job, "state")
    country = get_field(job, "country")

    location = get_field(
        job,
        "location",
        "cityStateCountry"
    )

    if not location:
        location = ", ".join(
            dict.fromkeys(
                v for v in [city, state, country] if v
            )
        )

    category = get_field(job, "category")
    department = get_field(job, "department")
    job_type = get_field(job, "type")

    date_posted = get_field(
        job,
        "postedDate",
        "dateCreated"
    )

    if not all([job_id, title, location]):

        errors.append(
            f"{title}: Missing basic job information"
        )

        continue

    if job_id in seen:
        continue

    job_url = f"{BASE}/global/en/job/{job_id}"

    print(f"Extracting: {title} | {location}")

    try:

        description = get_job_details(
            job_url,
            title
        )

    except Exception as error:

        print(f"FAILED: {title}: {error}")

        errors.append(
            f"{title}: {error}"
        )

        time.sleep(2)
        continue

    item = ET.SubElement(root, "job")

    fields = {
        "job_id": job_id,
        "title": title,
        "company": company,
        "location": location,
        "city": city,
        "state": state,
        "country": country,
        "category": category,
        "department": department,
        "job_type": job_type,
        "description": description,
        "date_posted": date_posted,
        "apply_url": job_url,
        "source_url": job_url
    }

    for key, value in fields.items():

        clean_value = re.sub(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f]",
            "",
            str(value or "")
        )

        ET.SubElement(item, key).text = clean_value

    seen.add(job_id)

    print(f"SUCCESS: {title}")

    time.sleep(2)


print("\nSCRAPE SUMMARY")
print(f"Jobs retrieved: {len(jobs)}")
print(f"Jobs validated: {len(seen)}")
print(f"Failed jobs: {len(errors)}")

if errors:

    for error in errors:
        print(error)

    raise RuntimeError(
        "Incomplete job extraction. "
        "Previous XML feed preserved."
    )

if not seen:

    raise RuntimeError(
        "No valid jobs. XML feed not updated."
    )


Path("public").mkdir(exist_ok=True)

tree = ET.ElementTree(root)
ET.indent(tree, space="  ")

temporary_file = Path("public/g42.xml.tmp")

tree.write(
    temporary_file,
    encoding="utf-8",
    xml_declaration=True
)

temporary_file.replace("public/g42.xml")

print("\nSUCCESS")
print(f"Successfully exported {len(seen)} jobs")
print("XML feed saved to public/g42.xml")
