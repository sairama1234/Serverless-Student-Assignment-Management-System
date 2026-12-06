
import os
import json
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Key

table = boto3.resource("dynamodb").Table(
    os.environ["TABLE_NAME"]
)

s3 = boto3.client("s3")


def now():
    return datetime.now(timezone.utc).isoformat()


def lambda_handler(event, context):
    print("Received S3 event:", json.dumps(event))

    processed = 0
    skipped = 0

    for record in event.get("detail", []) if isinstance(event.get("detail"), list) else [event.get("detail", {})]:
        bucket = record.get("bucket", {}).get("name")
        key = unquote_plus(record.get("object", {}).get("key", ""))

        if not bucket or not key.startswith("assignments/"):
            skipped += 1
            continue

        parts = key.split("/")

        if len(parts) != 4 or parts[2] != "submissions":
            skipped += 1
            continue

        assignment_id = parts[1]
        filename = parts[3]
        submission_id = filename.rsplit(".", 1)[0]

        if not assignment_id or not submission_id:
            skipped += 1
            continue

        # Confirm that the uploaded object exists.
        try:
            file_info = s3.head_object(
                Bucket=bucket,
                Key=key
            )
        except Exception as exc:
            print("Could not inspect uploaded file:", repr(exc))
            raise

        processed_at = now()

        submission_key = {
            "PK": f"ASSIGNMENT#{assignment_id}",
            "SK": f"SUBMISSION#{submission_id}"
        }

        # Store an event marker so the API can handle
        # events that arrive before the submission record.
        table.put_item(
            Item={
                "PK": f"ASSIGNMENT#{assignment_id}",
                "SK": f"EVENT#{submission_id}",
                "status": "PROCESSED",
                "objectKey": key,
                "processedAt": processed_at,
                "fileSize": file_info.get("ContentLength", 0)
            }
        )

        # Update the submission if the API has already created it.
        table.update_item(
            Key=submission_key,
            UpdateExpression=(
                "SET #status = :status, "
                "processedAt = :processed, "
                "fileSize = :size"
            ),
            ExpressionAttributeNames={
                "#status": "status"
            },
            ExpressionAttributeValues={
                ":status": "PROCESSED",
                ":processed": processed_at,
                ":size": file_info.get("ContentLength", 0)
            }
        )

        processed += 1

        print(
            f"Processed submission {submission_id} "
            f"for assignment {assignment_id}"
        )

    result = {
        "message": "S3 event processing completed",
        "processed": processed,
        "skipped": skipped
    }

    print(json.dumps(result))

    return result
