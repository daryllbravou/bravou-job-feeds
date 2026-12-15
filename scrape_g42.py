import requests
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urljoin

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

print("Starting G42 job scraper...")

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

    total = int(result["totalHits"])

    print(f"Retrieved {offset} of {total} jobs")

    if offset >= total:
        break

if not jobs:
    raise RuntimeError("No jobs found. Feed not updated.")

if len(jobs) < total:
    raise RuntimeError("Incomplete scrape. Feed not updated.")

print(f"Total jobs retrieved: {len(jobs)}")


def get_field(job, *keys):
    for key in keys:
        value = job.get(key)

        if isinstance(value, str) and value.strip():
            return value.strip()

        if isinstance(value, (int, float)):
            return str(value)

    return ""


root = ET.Element("jobs")
root.set(
    "generated_at",
    datetime.now(timezone.utc).isoformat()
)

seen = set()
errors = []

for job in jobs:

    job_id = get_field(
        job,
        "jobId",
        "reqId",
        "requisitionId",
        "id"
    )

    title = get_field(
        job,
        "title",
        "jobTitle",
        "name"
    )

    company = get_field(
        job,
        "companyName",
        "company",
        "hiringOrganization"
    ) or "G42"

    city = get_field(
        job,
        "city",
        "jobCity"
    )

    state = get_field(
        job,
        "state",
        "region",
        "jobState"
    )

    country = get_field(
        job,
        "country",
        "countryName",
        "jobCountry"
    )

    location = get_field(
        job,
        "location",
        "jobLocation",
        "locationName",
        "displayLocation"
    )

    if not location:
        location = ", ".join(
            dict.fromkeys(
                value for value in [
                    city,
                    state,
                    country
                ] if value
            )
        )

    description = get_field(
        job,
        "description",
        "jobDescription",
        "descriptionHtml",
        "jobDescriptionHtml",
        "fullDescription"
    )

    url = get_field(
        job,
        "jobUrl",
        "applyUrl",
        "url",
        "jobDetailUrl",
        "careerSiteUrl"
    )

    if url:
        url = urljoin(BASE, url)

    category = get_field(
        job,
        "category",
        "jobCategory"
    )

    job_type = get_field(
        job,
        "type",
        "jobType",
        "employmentType"
    )

    date_posted = get_field(
        job,
        "postedDate",
        "datePosted",
        "dateCreated",
        "postingDate"
    )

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

        print("\n-------------------------")
        print(f"JOB: {title}")
        print(f"MISSING FIELDS: {missing}")
        print(f"AVAILABLE FIELDS: {list(job.keys())}")
        print("JOB DATA:")
        print(json.dumps(
            job,
            indent=2,
            ensure_ascii=False,
            default=str
        ))
        print("-------------------------\n")

        errors.append({
            "title": title,
            "missing": missing
        })

        continue

    if job_id in seen:
        continue

    seen.add(job_id)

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
        "job_type": job_type,
        "description": description,
        "date_posted": date_posted,
        "apply_url": url,
        "source_url": url
    }

    for key, value in fields.items():
        ET.SubElement(item, key).text = str(value or "")

    print(f"VALIDATED: {title} | {location}")


print("\nSCRAPE SUMMARY")
print(f"Total records retrieved: {len(jobs)}")
print(f"Valid unique jobs: {len(seen)}")
print(f"Jobs with missing fields: {len(errors)}")

if errors:
    print(json.dumps(errors, indent=2))

    raise RuntimeError(
        "Some jobs have missing required fields. "
        "Previous XML feed preserved."
    )

if not seen:
    raise RuntimeError(
        "No valid jobs found. Feed not updated."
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
print(f"Successfully exported {len(seen)} jobs.")
print("XML feed saved to public/g42.xml")
