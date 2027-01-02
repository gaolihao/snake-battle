"""Put Snake Battle's public page on AWS, or take all of it down.

python3 deploy/aws/run.py up
python3 deploy/aws/run.py down

Meant for AWS CloudShell, the terminal inside the AWS website, which is already signed in. That way
no AWS keys are ever made or saved on a computer.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[2]
NAME = "snake-battle"
REGION = "us-east-1"  # CloudFront's firewall and its $0 plan can only be set up from here
KINDS = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".py": "text/plain; charset=utf-8",
}


def client(service: str):
    return boto3.client(service, region_name=REGION)


def outputs() -> dict:
    stack = client("cloudformation").describe_stacks(StackName=NAME)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def exists() -> bool:
    try:
        client("cloudformation").describe_stacks(StackName=NAME)
    except ClientError as error:
        if "does not exist" in str(error):
            return False
        raise
    return True


def up(email: str) -> None:
    formation = client("cloudformation")
    if exists():
        state = formation.describe_stacks(StackName=NAME)["Stacks"][0]["StackStatus"]
        if state in ("ROLLBACK_COMPLETE", "ROLLBACK_FAILED"):
            raise SystemExit("The last try failed. Run `down` first, then `up` again.")
    print("1/2 Setting up AWS. This takes about 10 minutes")
    asked = {
        "StackName": NAME,
        "TemplateBody": (Path(__file__).parent / "template.yaml").read_text(encoding="utf-8"),
        "Parameters": [{"ParameterKey": "Email", "ParameterValue": email}],
    }
    try:
        if exists():
            formation.update_stack(**asked)
            formation.get_waiter("stack_update_complete").wait(StackName=NAME)
        else:
            formation.create_stack(**asked)
            formation.get_waiter("stack_create_complete").wait(StackName=NAME)
    except ClientError as error:
        if "No updates are to be performed" not in str(error):
            raise
    except Exception:
        explain(formation)
        raise SystemExit(
            "AWS undid the setup. Run `down` to clear away what's left of it."
        ) from None

    print("2/2 Sending the game")
    made, files = outputs(), client("s3")
    with tempfile.TemporaryDirectory() as folder:
        site, builder = Path(folder) / "site", ROOT / "scripts" / "build_page.py"
        subprocess.run([sys.executable, str(builder), str(site), made["Address"] + "/"], check=True)
        for file in sorted(f for f in site.rglob("*") if f.is_file() and f.name != ".nojekyll"):
            files.put_object(
                Bucket=made["Bucket"],
                Key=f"site/{file.relative_to(site).as_posix()}",
                Body=file.read_bytes(),
                ContentType=KINDS.get(file.suffix, "application/octet-stream"),
                CacheControl="max-age=300",
            )
    print(f"\nReady: {made['Address']}")


def explain(formation) -> None:
    for event in formation.describe_stack_events(StackName=NAME)["StackEvents"]:
        if event["ResourceStatus"].endswith("FAILED"):
            print(f"  {event['LogicalResourceId']}: {event.get('ResourceStatusReason', '')}")


def down() -> None:
    if not exists():
        print("Nothing is on AWS.")
        return
    formation = client("cloudformation")
    parts = formation.describe_stack_resources(StackName=NAME)["StackResources"]
    buckets = [
        p["PhysicalResourceId"]
        for p in parts
        if p["ResourceType"] == "AWS::S3::Bucket" and p["ResourceStatus"] != "DELETE_COMPLETE"
    ]
    for bucket in filter(None, buckets):
        boto3.resource("s3", region_name=REGION).Bucket(bucket).objects.all().delete()
    print("Deleting everything. This takes about 10 minutes")
    formation.delete_stack(StackName=NAME)
    try:
        formation.get_waiter("stack_delete_complete").wait(StackName=NAME)
    except Exception:
        explain(formation)
        raise SystemExit("Some of it is still there. Run `down` again in a few minutes.") from None
    print("Everything is gone.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=["up", "down"])
    what = parser.parse_args().what
    if what == "up":
        email = input("Where should AWS write if anything ever costs money? Email: ").strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise SystemExit("That isn't an email address.")
        up(email)
    elif input(f"Delete {NAME} and everything it stored on AWS? Type yes: ").strip() == "yes":
        down()


if __name__ == "__main__":
    main()
