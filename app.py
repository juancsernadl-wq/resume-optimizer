"""Flask web interface for the Resume Optimizer."""

import json
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

from db import delete_analysis, get_history, init_db, save_analysis
from resume_optimizer import (
    extract_ats_score,
    extract_match_score,
    extract_pdf_text,
    run_analysis,
    save_output,
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload limit
init_db()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    # --- Validate inputs ---
    if "resume" not in request.files:
        return jsonify({"error": "No resume file received."}), 400

    resume_file = request.files["resume"]
    job_description = request.form.get("job_description", "").strip()

    if not resume_file.filename:
        return jsonify({"error": "No file selected."}), 400
    if not resume_file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Resume must be a PDF file."}), 400
    if not job_description:
        return jsonify({"error": "Job description cannot be empty."}), 400

    # --- Process ---
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            resume_file.save(tmp.name)
            tmp_path = Path(tmp.name)

        resume_text = extract_pdf_text(tmp_path)
        if not resume_text.strip():
            return jsonify(
                {"error": "Could not extract text from the PDF. Is it a scanned image?"}
            ), 400

        analysis, auth_warning = run_analysis(resume_text, job_description)

        saved_path = save_output(
            analysis,
            Path(resume_file.filename),
            Path("job_description.txt"),
        )
        print(f"Analysis saved → {saved_path}")

        # Persist to history
        job_title = (job_description.split("\n")[0].strip() or job_description)[:60]
        save_analysis(
            resume_filename=resume_file.filename,
            job_title=job_title,
            match_score=extract_match_score(analysis),
            ats_score=extract_ats_score(analysis),
            auth_warning=auth_warning,
        )

        payload = {"analysis": analysis}
        if auth_warning:
            payload["auth_warning"] = auth_warning
        return jsonify(payload)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 500
    except Exception as exc:
        return jsonify({"error": f"Analysis failed: {exc}"}), 500
    finally:
        if tmp_path and tmp_path.exists():
            os.unlink(tmp_path)


@app.route("/analyze-batch", methods=["POST"])
def analyze_batch():
    if "resume" not in request.files:
        return jsonify({"error": "No resume file received."}), 400

    resume_file = request.files["resume"]

    try:
        job_descriptions = json.loads(request.form.get("job_descriptions", "[]"))
    except (json.JSONDecodeError, ValueError):
        return jsonify({"error": "Invalid job_descriptions JSON."}), 400

    if not isinstance(job_descriptions, list) or not job_descriptions:
        return jsonify({"error": "job_descriptions must be a non-empty array."}), 400
    if len(job_descriptions) > 10:
        return jsonify({"error": "Maximum 10 job descriptions per batch."}), 400
    for jd in job_descriptions:
        if not isinstance(jd, dict) or not jd.get("title") or not jd.get("description"):
            return jsonify({"error": "Each item needs 'title' and 'description' fields."}), 400

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            resume_file.save(tmp.name)
            tmp_path = Path(tmp.name)

        resume_text = extract_pdf_text(tmp_path)
        if not resume_text.strip():
            return jsonify({"error": "Could not extract text from the PDF."}), 400

        results = []
        for jd in job_descriptions:
            analysis, auth_warning = run_analysis(resume_text, jd["description"])
            results.append({
                "title": jd["title"],
                "match_score": extract_match_score(analysis),
                "ats_score": extract_ats_score(analysis),
                "auth_warning": auth_warning,
                "full_analysis": analysis,
            })

        return jsonify({"results": results})

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 500
    except Exception as exc:
        return jsonify({"error": f"Batch analysis failed: {exc}"}), 500
    finally:
        if tmp_path and tmp_path.exists():
            os.unlink(tmp_path)


@app.route("/history")
def history():
    try:
        return jsonify({"analyses": get_history()})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/history/<int:entry_id>", methods=["DELETE"])
def delete_history(entry_id):
    try:
        found = delete_analysis(entry_id)
        return jsonify({"deleted": found})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    app.run(debug=True, threaded=True)
