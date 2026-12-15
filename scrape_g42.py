import requests
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone

BASE = "https://careers.g42.ai"
API = BASE + "/widgets"

session = requests.Session()
session.headers.update({
    "User-Agent": "BravouJobFeeds/1.0",
    "Accept": "application/json"
})

jobs = []
offset = 0
page_size = 100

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

    if not batch:
        break

    jobs.extend(batch)
    offset += len(batch)

    if offset >= int(result["totalHits"]):
        break

if not jobs:
    raise RuntimeError("No jobs found. Feed not updated.")

root = ET.Element("jobs")
root.set("generated_at", datetime.now(timezone.utc).isoformat())

seen = set()

for job in jobs:
    job_id = str(job.get("jobId") or job.get("reqId") or "")
    title = job.get("title") or ""
    location = job.get("location") or ""
    description = job.get("description") or ""
    url = job.get("jobUrl") or ""

    if not location:
        location = ", ".join(
            str(job.get(key))
            for key in ["city", "state", "country"]
            if job.get(key)
        )

    if not isinstance(location, str):
        raise RuntimeError("Unexpected location format")

   required = {
        "job_id": job_id,
        "title": title,
        "location": location,
        "description": description,
        "url": url
    }

    missing = [
        key for key, value in required.items()
        if not value
    ]

    if missing:
        print(f"JOB: {title}")
        print(f"MISSING FIELDS: {missing}")
        print(f"AVAILABLE FIELDS: {list(job.keys())}")
        print(f"JOB DATA: {job}")

        raise RuntimeError(
            f"Missing fields: {missing}"
        )
        )

    if job_id in seen:
        continue

    seen.add(job_id)

    if url.startswith("/"):
        url = BASE + url

    item = ET.SubElement(root, "job")

    fields = {
        "job_id": job_id,
        "title": title,
        "company": job.get("companyName") or "G42",
        "location": location,
        "city": job.get("city"),
        "country": job.get("country"),
        "category": job.get("category"),
        "job_type": job.get("type"),
        "description": description,
        "date_posted": job.get("postedDate"),
        "apply_url": url,
        "source_url": url
    }

    for key, value in fields.items():
        ET.SubElement(item, key).text = str(value or "")

Path("public").mkdir(exist_ok=True)

tree = ET.ElementTree(root)
ET.indent(tree, space="  ")
tree.write(
    "public/g42.xml",
    encoding="utf-8",
    xml_declaration=True
)

print(f"Successfully exported {len(seen)} jobs.")
