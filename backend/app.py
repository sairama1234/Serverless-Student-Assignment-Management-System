
import os
import json
import uuid
import base64
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key, Attr


# AWS resources
table = boto3.resource("dynamodb").Table(
    os.environ["TABLE_NAME"]
)

AWS_REGION = os.environ.get("AWS_REGION", "ca-central-1")

s3 = boto3.client(
    "s3",
    region_name=AWS_REGION,
    endpoint_url=f"https://s3.{AWS_REGION}.amazonaws.com"
)

bucket = os.environ["UPLOAD_BUCKET"]


# Allowed submission file types
ALLOWED_EXTENSIONS = {
    "pdf", "doc", "docx", "txt", "zip",
    "py", "java", "ppt", "pptx", "xlsx", "csv"
}

MAX_BYTES = 10 * 1024 * 1024


def out(status, data):
    """Return a JSON API Gateway response."""

    def convert(value):
        if isinstance(value, Decimal):
            return (
                int(value)
                if value % 1 == 0
                else float(value)
            )
        return str(value)

    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps(data, default=convert)
    }


def body(event):
    """Read and decode the API request body."""

    raw = event.get("body") or "{}"

    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")

    return json.loads(raw)


def now():
    """Return current UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def lambda_handler(event, context):

    try:
        method = (
            event.get("requestContext", {})
            .get("http", {})
            .get("method", "")
        )

        path = event.get("rawPath", "")

        path_parameters = event.get("pathParameters") or {}

        assignment_id = path_parameters.get("assignment_id")

        # --------------------------------------------------
        # 1. LIST ALL ASSIGNMENTS
        # GET /assignments
        # --------------------------------------------------

        if method == "GET" and path == "/assignments":

            result = table.scan(
                FilterExpression=Attr("SK").eq("METADATA")
            )

            items = result.get("Items", [])

            while "LastEvaluatedKey" in result:
                result = table.scan(
                    FilterExpression=Attr("SK").eq("METADATA"),
                    ExclusiveStartKey=result["LastEvaluatedKey"]
                )
                items.extend(result.get("Items", []))

            items.sort(
                key=lambda item: item.get("createdAt", ""),
                reverse=True
            )

            return out(200, {
                "assignments": items
            })

        # --------------------------------------------------
        # 2. CREATE ASSIGNMENT
        # POST /assignments
        # --------------------------------------------------

        if method == "POST" and path == "/assignments":

            data = body(event)

            title = str(data.get("title", "")).strip()
            course = str(data.get("course", "")).strip()
            description = str(data.get("description", "")).strip()
            due_date = str(data.get("dueDate", "")).strip()

            if not all([title, course, description, due_date]):
                return out(400, {
                    "error": "All assignment fields are required"
                })

            assignment_id = str(uuid.uuid4())

            item = {
                "PK": f"ASSIGNMENT#{assignment_id}",
                "SK": "METADATA",
                "assignmentId": assignment_id,
                "title": title[:120],
                "course": course[:80],
                "description": description[:2000],
                "dueDate": due_date,
                "createdAt": now()
            }

            table.put_item(Item=item)

            return out(201, {
                "message": "Assignment created",
                "assignment": item
            })

        # --------------------------------------------------
        # 3. GET ONE ASSIGNMENT
        # GET /assignments/{assignment_id}
        # --------------------------------------------------

        if (
            method == "GET"
            and assignment_id
            and path.count("/") == 2
        ):

            result = table.get_item(
                Key={
                    "PK": f"ASSIGNMENT#{assignment_id}",
                    "SK": "METADATA"
                }
            )

            if "Item" not in result:
                return out(404, {
                    "error": "Assignment not found"
                })

            return out(200, {
                "assignment": result["Item"]
            })

        # --------------------------------------------------
        # 4. GENERATE S3 UPLOAD URL
        # POST /assignments/{assignment_id}/upload-url
        # --------------------------------------------------

        if (
            method == "POST"
            and assignment_id
            and path.endswith("/upload-url")
        ):

            data = body(event)

            filename = (
                str(data.get("filename", ""))
                .replace("\\", "/")
                .split("/")[-1]
            )

            extension = (
                filename.rsplit(".", 1)[-1].lower()
                if "." in filename
                else ""
            )

            size = int(data.get("size", 0))

            content_type = str(
                data.get("contentType")
                or "application/octet-stream"
            )

            if extension not in ALLOWED_EXTENSIONS:
                return out(400, {
                    "error": "File type is not allowed"
                })

            if size < 1 or size > MAX_BYTES:
                return out(400, {
                    "error": "File must be between 1 byte and 10 MB"
                })

            assignment = table.get_item(
                Key={
                    "PK": f"ASSIGNMENT#{assignment_id}",
                    "SK": "METADATA"
                }
            )

            if "Item" not in assignment:
                return out(404, {
                    "error": "Assignment not found"
                })

            submission_id = str(uuid.uuid4())

            object_key = (
                f"assignments/{assignment_id}/"
                f"submissions/{submission_id}.{extension}"
            )

            upload_url = s3.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": bucket,
                    "Key": object_key,
                    "ContentType": content_type
                },
                ExpiresIn=300
            )

            return out(200, {
                "uploadUrl": upload_url,
                "submissionId": submission_id,
                "objectKey": object_key,
                "contentType": content_type
            })

        # --------------------------------------------------
        # 5. RECORD STUDENT SUBMISSION
        # POST /assignments/{assignment_id}/submissions
        # --------------------------------------------------

        if (
            method == "POST"
            and assignment_id
            and path.endswith("/submissions")
        ):

            data = body(event)

            submission_id = str(
                data.get("submissionId", "")
            )

            student_name = str(
                data.get("studentName", "")
            ).strip()

            student_email = str(
                data.get("studentEmail", "")
            ).strip()

            filename = str(
                data.get("filename", "")
            ).strip()

            object_key = str(
                data.get("objectKey", "")
            )

            if not all([
                submission_id,
                student_name,
                student_email,
                filename,
                object_key
            ]) or "@" not in student_email:

                return out(400, {
                    "error": "Valid student and file information is required"
                })

            expected_prefix = (
                f"assignments/{assignment_id}/submissions/"
            )

            if not object_key.startswith(expected_prefix):
                return out(400, {
                    "error": "Invalid file reference"
                })

            # Verify the uploaded file exists in S3.
            try:
                file_info = s3.head_object(
                    Bucket=bucket,
                    Key=object_key
                )

            except Exception:
                return out(400, {
                    "error": "Uploaded file was not found in S3"
                })

            # Verify the assignment exists.
            assignment = table.get_item(
                Key={
                    "PK": f"ASSIGNMENT#{assignment_id}",
                    "SK": "METADATA"
                }
            )

            if "Item" not in assignment:
                return out(404, {
                    "error": "Assignment not found"
                })

            # Check whether the S3 event was processed already.
            event_marker = table.get_item(
                Key={
                    "PK": f"ASSIGNMENT#{assignment_id}",
                    "SK": f"EVENT#{submission_id}"
                },
                ConsistentRead=True
            ).get("Item")

            item = {
                "PK": f"ASSIGNMENT#{assignment_id}",
                "SK": f"SUBMISSION#{submission_id}",
                "submissionId": submission_id,
                "assignmentId": assignment_id,
                "studentName": student_name[:100],
                "studentEmail": student_email[:150],
                "filename": filename[:200],
                "objectKey": object_key,
                "submittedAt": now(),
                "status": (
                    "PROCESSED"
                    if event_marker
                    else "UPLOADED"
                ),
                "fileSize": file_info.get("ContentLength", 0)
            }

            if event_marker:
                item["processedAt"] = event_marker["processedAt"]

            table.put_item(Item=item)

            # Check again in case the S3 event arrived
            # between the first check and this write.
            if not event_marker:

                latest_marker = table.get_item(
                    Key={
                        "PK": f"ASSIGNMENT#{assignment_id}",
                        "SK": f"EVENT#{submission_id}"
                    },
                    ConsistentRead=True
                ).get("Item")

                if latest_marker:

                    table.update_item(
                        Key={
                            "PK": f"ASSIGNMENT#{assignment_id}",
                            "SK": f"SUBMISSION#{submission_id}"
                        },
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
                            ":processed": latest_marker["processedAt"],
                            ":size": latest_marker.get("fileSize", 0)
                        }
                    )

                    item["status"] = "PROCESSED"
                    item["processedAt"] = latest_marker["processedAt"]
                    item["fileSize"] = latest_marker.get("fileSize", 0)

            return out(201, {
                "message": "Submission recorded",
                "submission": item
            })

        # --------------------------------------------------
        # 6. LIST SUBMISSIONS FOR AN ASSIGNMENT
        # GET /assignments/{assignment_id}/submissions
        # --------------------------------------------------

        if (
            method == "GET"
            and assignment_id
            and path.endswith("/submissions")
        ):

            result = table.query(
                KeyConditionExpression=(
                    Key("PK").eq(f"ASSIGNMENT#{assignment_id}")
                    & Key("SK").begins_with("SUBMISSION#")
                )
            )

            items = result.get("Items", [])

            while "LastEvaluatedKey" in result:
                result = table.query(
                    KeyConditionExpression=(
                        Key("PK").eq(f"ASSIGNMENT#{assignment_id}")
                        & Key("SK").begins_with("SUBMISSION#")
                    ),
                    ExclusiveStartKey=result["LastEvaluatedKey"]
                )
                items.extend(result.get("Items", []))

            items.sort(
                key=lambda item: item.get("submittedAt", ""),
                reverse=True
            )

            return out(200, {
                "submissions": items
            })

        # --------------------------------------------------
        # 7. GENERATE DOWNLOAD URL
        # GET /submissions/{submission_id}/download-url
        # --------------------------------------------------

        if (
            method == "GET"
            and path.endswith("/download-url")
        ):

            submission_id = path_parameters.get("submission_id")

            if not submission_id:
                return out(400, {
                    "error": "Submission ID is required"
                })

            result = table.scan(
                FilterExpression=(
                    Attr("SK").begins_with("SUBMISSION#")
                    & Attr("submissionId").eq(submission_id)
                )
            )

            items = result.get("Items", [])

            while "LastEvaluatedKey" in result:
                result = table.scan(
                    FilterExpression=(
                        Attr("SK").begins_with("SUBMISSION#")
                        & Attr("submissionId").eq(submission_id)
                    ),
                    ExclusiveStartKey=result["LastEvaluatedKey"]
                )
                items.extend(result.get("Items", []))

            if not items:
                return out(404, {
                    "error": "Submission not found"
                })

            item = items[0]

            download_url = s3.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": bucket,
                    "Key": item["objectKey"],
                    "ResponseContentDisposition": "attachment"
                },
                ExpiresIn=300
            )

            return out(200, {
                "downloadUrl": download_url,
                "filename": item["filename"]
            })

        # --------------------------------------------------
        # 8. UNKNOWN ROUTE
        # --------------------------------------------------

        return out(404, {
            "error": "Route not found",
            "path": path,
            "method": method
        })

    except Exception as exc:

        print("Unhandled Lambda error:", repr(exc))

        return out(500, {
            "error": "Internal server error. Check the Lambda CloudWatch log."
        })
