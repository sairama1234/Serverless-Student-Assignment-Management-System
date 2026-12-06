
const $ = (id) => document.getElementById(id);

let assignments = [];

const base = () => API_BASE_URL.replace(/\/+$/, "");

function notice(message, type = "info") {
  $("notice").textContent = message;
  $("notice").className = "notice " + type;
}

async function api(path, options = {}) {
  if (!base()) {
    throw new Error("The application backend is not configured yet.");
  }

  const url = base() + path;
  const response = await fetch(url, options);

  const data = await response.json().catch(() => ({
    error: "Invalid API response"
  }));

  if (!response.ok) {
    throw new Error(data.error || `API error ${response.status}`);
  }

  return data;
}

function role() {
  const instructor = $("role").value === "instructor";

  $("instructorPanel").classList.toggle("hidden", !instructor);
  $("submissionsPanel").classList.toggle("hidden", !instructor);
  $("studentPanel").classList.toggle("hidden", instructor);
}

$("role").onchange = role;

$("refresh").onclick = load;
$("loadSubmissions").onclick = loadSubs;

async function load() {
  try {
    const data = await api("/assignments");
    assignments = data.assignments || [];

    $("assignments").replaceChildren();

    for (const id of ["assignmentSelect", "submissionAssignment"]) {
      $(id).innerHTML = '<option value="">Choose an assignment</option>';
    }

    if (!assignments.length) {
      $("assignments").textContent = "No assignments yet. Create the first one.";
    }

    assignments.forEach((assignment) => {
      const card = document.createElement("article");
      card.className = "assignment";

      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = assignment.course;

      const heading = document.createElement("h3");
      heading.textContent = assignment.title;

      const description = document.createElement("p");
      description.textContent = assignment.description;

      const dueDate = document.createElement("small");
      dueDate.textContent = "Due: " + assignment.dueDate;

      card.append(tag, heading, description, dueDate);
      $("assignments").append(card);

      for (const id of ["assignmentSelect", "submissionAssignment"]) {
        const option = document.createElement("option");
        option.value = assignment.assignmentId;
        option.textContent = assignment.title + " (" + assignment.course + ")";
        $(id).append(option);
      }
    });

    notice(
      `Loaded ${assignments.length} assignment(s) successfully.`,
      "success"
    );
  } catch (error) {
    notice(error.message, "error");
  }
}

$("createForm").onsubmit = async (event) => {
  event.preventDefault();

  try {
    const payload = Object.fromEntries(
      new FormData(event.target).entries()
    );

    await api("/assignments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    event.target.reset();
    notice("Assignment created and stored in DynamoDB.", "success");

    await load();
  } catch (error) {
    notice(error.message, "error");
  }
};

$("submitForm").onsubmit = async (event) => {
  event.preventDefault();

  const formData = new FormData(event.target);
  const file = formData.get("file");
  const assignmentId = $("assignmentSelect").value;

  if (!assignmentId) {
    return notice("Choose an assignment.", "error");
  }

  if (!file || !file.name) {
    return notice("Choose a file.", "error");
  }

  if (file.size > 10 * 1024 * 1024) {
    return notice("File must be 10 MB or smaller.", "error");
  }

  try {
    notice("Requesting a secure upload URL...");

    const signed = await api(
      `/assignments/${encodeURIComponent(assignmentId)}/upload-url`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: file.name,
          contentType: file.type || "application/octet-stream",
          size: file.size
        })
      }
    );

    const uploadResponse = await fetch(signed.uploadUrl, {
      method: "PUT",
      headers: {
        "Content-Type": signed.contentType
      },
      body: file
    });

    if (!uploadResponse.ok) {
      throw new Error(
        `S3 upload failed (${uploadResponse.status}); check bucket CORS.`
      );
    }

    await api(
      `/assignments/${encodeURIComponent(assignmentId)}/submissions`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          submissionId: signed.submissionId,
          objectKey: signed.objectKey,
          filename: file.name,
          studentName: formData.get("studentName"),
          studentEmail: formData.get("studentEmail")
        })
      }
    );

    event.target.reset();

    notice(
      "File uploaded to private S3; submission saved in DynamoDB.",
      "success"
    );
  } catch (error) {
    notice(error.message, "error");
  }
};

async function loadSubs() {
  const assignmentId = $("submissionAssignment").value;

  if (!assignmentId) {
    return notice("Choose an assignment first.", "error");
  }

  try {
    const data = await api(
      `/assignments/${encodeURIComponent(assignmentId)}/submissions`
    );

    $("submissions").replaceChildren();

    if (!data.submissions || !data.submissions.length) {
      $("submissions").textContent = "No submissions yet.";
    }

    (data.submissions || []).forEach((submission) => {
      const row = document.createElement("div");
      row.className = "submission";

      const info = document.createElement("div");

      const name = document.createElement("b");
      name.textContent =
        submission.studentName + " — " + submission.filename;

      const details = document.createElement("small");
      details.textContent =
        submission.studentEmail +
        " · " +
        new Date(submission.submittedAt).toLocaleString() +
        " · Status: " +
        (submission.status || "UPLOADED");

      info.append(name, details);

      const button = document.createElement("button");
      button.className = "secondary";
      button.textContent = "Download";

      button.onclick = async () => {
        try {
          const result = await api(
            `/submissions/${encodeURIComponent(submission.submissionId)}/download-url`
          );

          window.open(result.downloadUrl, "_blank", "noopener");
        } catch (error) {
          notice(error.message, "error");
        }
      };

      row.append(info, button);
      $("submissions").append(row);
    });

    notice(
      `Loaded ${(data.submissions || []).length} submission(s).`,
      "success"
    );
  } catch (error) {
    notice(error.message, "error");
  }
}

// Set the Course input placeholder
const courseInput = document.querySelector('#createForm [name="course"]');

if (courseInput) {
  courseInput.placeholder = "Enter course number";
}

// Automatically initialize the application
role();
load();
