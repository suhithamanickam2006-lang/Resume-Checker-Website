import json
import os
import re
from datetime import datetime

from bson import ObjectId
from pymongo import DESCENDING, MongoClient

MONGO_URI = os.environ.get("MONGO_URI", "")
DB_NAME = os.environ.get("MONGO_DB_NAME", "placement_cell")

_client = None


def get_db():
    """Return the MongoDB database instance."""
    global _client
    if not MONGO_URI:
        raise RuntimeError("MONGO_URI environment variable is not set.")
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client[DB_NAME]


def _to_oid(value):
    """Safely convert string IDs to MongoDB ObjectId."""
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def init_db():
    """Verify MongoDB connection and ensure indexes exist."""
    try:
        db = get_db()
        db.students.create_index("roll_number", unique=True)
        db.resumes.create_index([("upload_timestamp", DESCENDING)])
        print("[Database] Connected to MongoDB Atlas successfully.")
    except Exception as error:
        print(f"[Database Error] MongoDB initialization failed: {error}")


def save_student(roll_number, name, email, phone="", branch="", graduation_year=None):
    db = get_db()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    db.students.update_one(
        {"roll_number": roll_number},
        {
            "$set": {
                "name": name,
                "email": email,
                "phone": phone,
                "branch": branch,
                "graduation_year": graduation_year,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    student = db.students.find_one({"roll_number": roll_number})
    return str(student["_id"]) if student else None


def save_resume(student_id, file_name, file_path, file_size, extracted_text):
    db = get_db()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    doc = {
        "student_id": str(student_id),
        "file_name": file_name,
        "file_path": file_path,
        "file_size": file_size,
        "extracted_text": extracted_text,
        "upload_timestamp": now,
        "analysis": None,
        "grammar_issues": [],
        "missing_fields": [],
    }
    res = db.resumes.insert_one(doc)
    return str(res.inserted_id)


def save_analysis_results(
    resume_id,
    ats_score,
    contact_score,
    sections_score,
    skills_score,
    grammar_score,
    formatting_score,
    status_level,
    detected_skills,
    target_role,
    summary_feedback,
):
    db = get_db()
    oid = _to_oid(resume_id)
    if not oid:
        return

    if isinstance(detected_skills, (list, dict)):
        skills_list = detected_skills
        skills_str = json.dumps(detected_skills)
    else:
        skills_str = str(detected_skills or "[]")
        try:
            skills_list = json.loads(skills_str)
        except Exception:
            skills_list = []

    db.resumes.update_one(
        {"_id": oid},
        {
            "$set": {
                "analysis": {
                    "ats_score": float(ats_score),
                    "contact_score": float(contact_score or 0.0),
                    "sections_score": float(sections_score or 0.0),
                    "skills_score": float(skills_score or 0.0),
                    "grammar_score": float(grammar_score or 0.0),
                    "formatting_score": float(formatting_score or 0.0),
                    "status_level": status_level or "Needs Improvement",
                    "detected_skills": skills_str,
                    "detected_skills_list": skills_list,
                    "target_role": target_role or "Software Engineer",
                    "summary_feedback": summary_feedback or "",
                    "created_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                }
            }
        },
    )


def save_grammar_issues(resume_id, grammar_issues):
    if not grammar_issues:
        return
    db = get_db()
    oid = _to_oid(resume_id)
    if not oid:
        return

    formatted = [
        {
            "resume_id": str(resume_id),
            "issue_type": issue.get("issue_type", "Grammar"),
            "rule_id": issue.get("rule_id", ""),
            "message": issue.get("message", ""),
            "context_snippet": issue.get("context_snippet", ""),
            "suggested_fix": issue.get("suggested_fix", ""),
            "char_offset": issue.get("char_offset", 0),
        }
        for issue in grammar_issues
    ]
    db.resumes.update_one({"_id": oid}, {"$set": {"grammar_issues": formatted}})


def save_missing_fields(resume_id, missing_fields):
    if not missing_fields:
        return
    db = get_db()
    oid = _to_oid(resume_id)
    if not oid:
        return

    formatted = [
        {
            "resume_id": str(resume_id),
            "field_name": item.get("field_name", ""),
            "field_category": item.get("field_category", "General"),
            "severity": item.get("severity", "Medium"),
            "suggestion": item.get("suggestion", ""),
        }
        for item in missing_fields
    ]
    db.resumes.update_one({"_id": oid}, {"$set": {"missing_fields": formatted}})


def get_result_by_resume_id(resume_id):
    db = get_db()
    oid = _to_oid(resume_id)
    if not oid:
        return None

    resume = db.resumes.find_one({"_id": oid})
    if not resume:
        return None

    student_oid = _to_oid(resume.get("student_id"))
    student = db.students.find_one({"_id": student_oid}) if student_oid else {}
    student = student or {}
    analysis = resume.get("analysis") or {}

    info = {
        "resume_id": str(resume["_id"]),
        "file_name": resume.get("file_name", ""),
        "file_size": resume.get("file_size", 0),
        "upload_timestamp": resume.get("upload_timestamp", ""),
        "extracted_text": resume.get("extracted_text", ""),
        "student_id": str(student.get("_id", "")),
        "roll_number": student.get("roll_number", ""),
        "name": student.get("name", ""),
        "email": student.get("email", ""),
        "phone": student.get("phone", ""),
        "branch": student.get("branch", ""),
        "graduation_year": student.get("graduation_year"),
        "ats_score": analysis.get("ats_score", 0.0),
        "contact_score": analysis.get("contact_score", 0.0),
        "sections_score": analysis.get("sections_score", 0.0),
        "skills_score": analysis.get("skills_score", 0.0),
        "grammar_score": analysis.get("grammar_score", 0.0),
        "formatting_score": analysis.get("formatting_score", 0.0),
        "status_level": analysis.get("status_level", "Needs Improvement"),
        "detected_skills": analysis.get("detected_skills", "[]"),
        "detected_skills_list": analysis.get("detected_skills_list", []),
        "target_role": analysis.get("target_role", "Software Engineer"),
        "summary_feedback": analysis.get("summary_feedback", ""),
    }

    return {
        "info": info,
        "grammar_issues": resume.get("grammar_issues", []),
        "missing_fields": resume.get("missing_fields", []),
    }


def search_resumes(query=None, branch=None, status=None, role=None, limit=200):
    db = get_db()
    students_map = {str(s["_id"]): s for s in db.students.find()}

    results = []
    cursor = db.resumes.find().sort("upload_timestamp", DESCENDING)

    for resume in cursor:
        student = students_map.get(str(resume.get("student_id")), {})
        analysis = resume.get("analysis") or {}

        name = student.get("name", "")
        roll = student.get("roll_number", "")
        email = student.get("email", "")
        st_branch = student.get("branch", "")
        ats_score = analysis.get("ats_score")
        target_role = analysis.get("target_role", "")

        if query:
            q = query.lower()
            if q not in name.lower() and q not in roll.lower() and q not in email.lower():
                continue
        if branch and branch != "All" and st_branch != branch:
            continue
        if status == "Ready" and (ats_score is None or ats_score < 75):
            continue
        if status == "NeedsWork" and (ats_score is None or ats_score >= 75):
            continue
        if role and role != "All" and target_role != role:
            continue

        results.append(
            {
                "resume_id": str(resume["_id"]),
                "file_name": resume.get("file_name", ""),
                "upload_timestamp": resume.get("upload_timestamp", ""),
                "roll_number": roll,
                "name": name,
                "branch": st_branch,
                "email": email,
                "phone": student.get("phone", ""),
                "graduation_year": student.get("graduation_year"),
                "ats_score": ats_score,
                "status_level": analysis.get("status_level", ""),
                "target_role": target_role,
                "skills_score": analysis.get("skills_score", 0.0),
                "grammar_score": analysis.get("grammar_score", 0.0),
            }
        )
        if len(results) >= limit:
            break

    return results


def get_all_resumes(limit=50):
    return search_resumes(limit=limit)


def get_student_resumes(roll_number):
    return search_resumes(query=roll_number)


def get_tpo_analytics():
    db = get_db()
    analytics = {
        "total_resumes": 0,
        "avg_score": 0.0,
        "ready_count": 0,
        "needs_work_count": 0,
        "departments": [],
        "roles": [],
    }
    try:
        students_map = {str(s["_id"]): s for s in db.students.find()}
        resumes = list(db.resumes.find({"analysis": {"$ne": None}}))

        total = len(resumes)
        if total == 0:
            return analytics

        scores = [float(r["analysis"].get("ats_score", 0)) for r in resumes]
        analytics["total_resumes"] = total
        analytics["avg_score"] = round(sum(scores) / total, 1)
        analytics["ready_count"] = sum(1 for s in scores if s >= 75)
        analytics["needs_work_count"] = sum(1 for s in scores if s < 75)

        dept_stats = {}
        role_counts = {}

        for r in resumes:
            score = float(r["analysis"].get("ats_score", 0))
            role = r["analysis"].get("target_role", "Software Engineer")
            role_counts[role] = role_counts.get(role, 0) + 1

            student = students_map.get(str(r.get("student_id")), {})
            branch = student.get("branch") or "Unknown"
            if branch not in dept_stats:
                dept_stats[branch] = {"count": 0, "total_score": 0.0}
            dept_stats[branch]["count"] += 1
            dept_stats[branch]["total_score"] += score

        analytics["departments"] = sorted(
            [
                {
                    "branch": b,
                    "count": d["count"],
                    "avg_dept_score": round(d["total_score"] / d["count"], 1),
                }
                for b, d in dept_stats.items()
            ],
            key=lambda x: x["count"],
            reverse=True,
        )

        analytics["roles"] = sorted(
            [{"target_role": r, "count": c} for r, c in role_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )
    except Exception as error:
        print(f"[Analytics Error] {error}")

    return analytics


def get_stats():
    return get_tpo_analytics()


def delete_resume(resume_id):
    db = get_db()
    oid = _to_oid(resume_id)
    if not oid:
        return False
    try:
        db.resumes.delete_one({"_id": oid})
        return True
    except Exception as error:
        print(f"[Delete Error] {error}")
        return False
