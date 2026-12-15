"""
CivicConnect AI — Tool Definitions for GenAI Chatbot
Contains pure Python tool functions that query live application data from
Supabase PostgreSQL / application services with strict parameter validation.
"""

import json
import logging
from typing import Dict, List, Any, Optional
from app.services.supabase_service import supabase_service
from app.services.similarity_service import similarity_service
from app.services.priority_service import priority_engine
from app.models.issue import SimilaritySearchRequest

logger = logging.getLogger("civicconnect.ai.tools")


# ====================================================================
# 1. CITIZEN TOOLS
# ====================================================================

def get_my_complaints(user_id: str) -> Dict[str, Any]:
    """Retrieves all complaints submitted by the authenticated citizen."""
    if not user_id or user_id == "anonymous-user":
        return {
            "status": "success",
            "count": 0,
            "complaints": [],
            "note": "User is not signed in. Invite them to sign in to view personal complaint history.",
            "source_type": "database",
            "source_label": "Citizen Account Check"
        }
    try:
        complaints = supabase_service.list_citizen_complaints(citizen_id=user_id)
        results = []
        for c in complaints:
            results.append({
                "complaint_id": c.id,
                "civic_issue_id": c.civic_issue_id,
                "description": c.original_text,
                "category": c.category,
                "area": c.area,
                "landmark": c.landmark,
                "status": c.status.value if hasattr(c.status, "value") else str(c.status),
                "accident_reported": c.accident_reported,
                "created_at": c.created_at.isoformat() if hasattr(c.created_at, "isoformat") else str(c.created_at)
            })
        return {
            "status": "success",
            "count": len(results),
            "complaints": results,
            "source_type": "database",
            "source_label": f"Your {len(results)} Reported Complaints"
        }
    except Exception as e:
        logger.error(f"Error in get_my_complaints: {e}")
        return {"status": "error", "message": f"Could not retrieve complaints: {str(e)}", "complaints": []}


def get_my_supported_issues(user_id: str) -> Dict[str, Any]:
    """Retrieves all civic issues supported / upvoted by the authenticated citizen."""
    if not user_id or user_id == "anonymous-user":
        return {
            "status": "success",
            "count": 0,
            "supported_issues": [],
            "note": "User is not signed in. Invite them to sign in to view supported issues.",
            "source_type": "database",
            "source_label": "Citizen Account Check"
        }
    try:
        issues = supabase_service.list_supported_issues(citizen_id=user_id)
        results = []
        for i in issues:
            results.append({
                "issue_id": i.id,
                "title": i.title,
                "category": i.category,
                "area": i.area,
                "landmark": i.landmark,
                "status": i.status.value if hasattr(i.status, "value") else str(i.status),
                "priority_level": i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level),
                "priority_score": i.priority_score,
                "support_count": i.support_count
            })
        return {
            "status": "success",
            "count": len(results),
            "supported_issues": results,
            "source_type": "database",
            "source_label": f"Your {len(results)} Supported Civic Issues"
        }
    except Exception as e:
        logger.error(f"Error in get_my_supported_issues: {e}")
        return {"status": "error", "message": f"Could not retrieve supported issues: {str(e)}", "supported_issues": []}


def get_issue(issue_id: str) -> Dict[str, Any]:
    """Retrieves full details of a specific civic issue by ID."""
    try:
        issue = supabase_service.get_issue_detail(issue_id)
        if not issue:
            return {"status": "not_found", "message": f"No civic issue found with ID {issue_id}."}

        return {
            "status": "success",
            "issue": {
                "id": issue.id,
                "title": issue.title,
                "description": issue.description,
                "category": issue.category,
                "area": issue.area,
                "landmark": issue.landmark,
                "latitude": issue.latitude,
                "longitude": issue.longitude,
                "status": issue.status.value if hasattr(issue.status, "value") else str(issue.status),
                "priority_level": issue.priority_level.value if hasattr(issue.priority_level, "value") else str(issue.priority_level),
                "priority_score": issue.priority_score,
                "support_count": issue.support_count,
                "complaints_count": issue.complaints_count,
                "evidence_count": issue.evidence_count,
                "created_at": issue.created_at.isoformat() if hasattr(issue.created_at, "isoformat") else str(issue.created_at)
            },
            "source_type": "database",
            "source_label": f"Civic Issue #{issue.id[:8]} ({issue.title})"
        }
    except Exception as e:
        logger.error(f"Error in get_issue: {e}")
        return {"status": "error", "message": str(e)}


_SEARCH_STOPWORDS = {
    "what", "are", "the", "is", "in", "our", "my", "your", "this", "that", "here",
    "problem", "problems", "issue", "issues", "complaint", "complaints",
    "issued", "reported", "open", "active", "current", "all", "any",
    "list", "show", "find", "tell", "me", "about", "area", "ward", "locality",
    "mysuru", "mysore", "civic", "happening", "there", "please", "for", "of",
    "status", "details", "summary", "overview", "update", "updates", "info",
    "information", "explain", "how", "many", "much", "do", "does", "can", "will",
    "give", "get", "check", "exist", "exists", "available", "right", "now"
}


def _serialize_issue_summary(i: Any) -> Dict[str, Any]:
    return {
        "id": i.id,
        "title": i.title,
        "category": i.category,
        "area": i.area,
        "landmark": i.landmark,
        "status": i.status.value if hasattr(i.status, "value") else str(i.status),
        "priority_level": i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level),
        "priority_score": i.priority_score,
        "support_count": i.support_count,
        "complaints_count": i.complaints_count
    }


_MULTILINGUAL_TOPIC_ALIASES: Dict[str, List[str]] = {
    "ನೀರು": ["water", "pipe", "leak", "sewage"],
    "ನೀರಿನ": ["water", "pipe", "leak", "sewage"],
    "ಜಲ": ["water"],
    "ಒಳಚರಂಡಿ": ["sewage", "drain", "manhole"],
    "ಚರಂಡಿ": ["drain", "sewage", "manhole"],
    "ರಸ್ತೆ": ["road", "pothole", "footpath"],
    "ರಸ್ತೆಯ": ["road", "pothole", "footpath"],
    "ಗುಂಡಿ": ["pothole", "crater", "road"],
    "ಕಸ": ["garbage", "waste", "sanitation", "trash"],
    "ತ್ಯಾಜ್ಯ": ["waste", "garbage"],
    "ದೀಪ": ["light", "streetlight", "lamp"],
    "ಬೀದಿದೀಪ": ["streetlight", "light"],
    "ವಿದ್ಯುತ್": ["electricity", "power", "cable", "wire"],
    "ಅಪಾಯ": ["hazard", "danger", "safety", "cable"],
    "ಮರ": ["tree", "branch"],
    "ಗೋಕುಲಂ": ["gokulam"],
    "ಕುವೆಂಪುನಗರ": ["kuvempunagar"],
    "ವಿಜಯನಗರ": ["vijayanagar"],
    "ಹೆಬ್ಬಾಳ್": ["hebbal"],
    "सरस्वतीपुरम": ["saraswathipuram"],
    "गोकुलम": ["gokulam"],
    "कुवेम्पुनगर": ["kuvempunagar"],
    "विजयनगर": ["vijayanagar"],
    "हेब्बाल": ["hebbal"],
    "पानी": ["water", "pipe", "leak"],
    "जल": ["water", "drain"],
    "सीवेज": ["sewage", "drain", "manhole"],
    "नाली": ["drain", "sewage"],
    "सड़क": ["road", "pothole", "footpath"],
    "गड्ढे": ["pothole", "crater", "road"],
    "गड्ढा": ["pothole", "crater", "road"],
    "कचरा": ["garbage", "waste", "sanitation"],
    "कूड़ा": ["garbage", "waste"],
    "बिजली": ["electricity", "power", "cable", "wire"],
    "लाइट": ["light", "streetlight"],
    "स्ट्रीटलाइट": ["streetlight", "light"],
    "पेड़": ["tree"]
}


def _expand_multilingual_tokens(query: str) -> List[str]:
    q_raw = (query or "").lower().strip()
    tokens: List[str] = []
    for k, mapped in _MULTILINGUAL_TOPIC_ALIASES.items():
        if k in q_raw:
            tokens.extend(mapped)
    for tok in q_raw.replace(",", " ").replace("?", " ").split():
        if len(tok) >= 3 and tok not in _SEARCH_STOPWORDS and tok.isascii():
            tokens.append(tok)
    return list(dict.fromkeys(tokens))


def search_issues(query: str = "", area: Optional[str] = None, category: Optional[str] = None) -> Dict[str, Any]:
    """Searches live civic issues across Mysuru by keywords, locality, and category."""
    try:
        all_issues = supabase_service.list_civic_issues(status="all", limit=50)
        q_tokens = _expand_multilingual_tokens(query)
        area_clean = None if not area or area.strip().lower() in ("all", "mysuru", "mysore", "mysuru city-wide", "our area", "my area", "here", "local") else area.strip().lower()

        scored: List[tuple] = []
        for i in all_issues:
            haystack = " ".join([
                i.title or "",
                i.description or "",
                i.landmark or "",
                i.category or "",
                i.area or "",
                i.status.value if hasattr(i.status, "value") else str(i.status)
            ]).lower()

            area_match = True
            if area_clean:
                i_area = (i.area or "").lower()
                i_landmark = (i.landmark or "").lower()
                area_match = (area_clean in i_area or i_area in area_clean or area_clean in i_landmark)

            cat_match = True
            if category and category.lower() != "all":
                cat_low = category.lower()
                i_cat = (i.category or "").lower()
                cat_match = (cat_low in i_cat or i_cat in cat_low)

            if not (area_match and cat_match):
                continue

            if not q_tokens:
                scored.append((1, i.priority_score or 0, _serialize_issue_summary(i)))
            else:
                hits = sum(1 for tok in q_tokens if tok in haystack)
                if hits > 0:
                    scored.append((hits, i.priority_score or 0, _serialize_issue_summary(i)))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        filtered = [item[2] for item in scored]

        return {
            "status": "success",
            "query": query,
            "area_filter": area,
            "category_filter": category,
            "count": len(filtered),
            "issues": filtered[:10],
            "source_type": "database",
            "source_label": f"Mysuru Civic Database ({len(filtered)} matches)"
        }
    except Exception as e:
        logger.error(f"Error in search_issues: {e}")
        return {"status": "error", "message": str(e), "issues": []}


def find_similar_issues(complaint_text: str, area: Optional[str] = None, landmark: Optional[str] = None) -> Dict[str, Any]:
    """Uses the embedding similarity engine to detect duplicate or nearby matching civic issues."""
    try:
        sim_res = similarity_service.find_similar_issues(SimilaritySearchRequest(
            text=complaint_text,
            area=area,
            landmark=landmark
        ))
        matches = []
        for m in sim_res.matched_issues:
            matches.append({
                "id": m.id,
                "title": m.title,
                "category": m.category,
                "area": m.area,
                "landmark": m.landmark,
                "status": m.status,
                "priority_level": m.priority_level,
                "support_count": m.support_count,
                "complaints_count": m.complaint_count,
                "similarity_score": m.similarity_score,
                "recommendation": m.recommendation,
                "match_reasons": m.match_reasons
            })

        return {
            "status": "success",
            "found_matches": sim_res.found_matches,
            "count": len(matches),
            "suggested_action": sim_res.suggested_action,
            "matched_issues": matches,
            "source_type": "similarity_engine",
            "source_label": "AI Similarity & Deduplication Engine"
        }
    except Exception as e:
        logger.error(f"Error in find_similar_issues: {e}")
        return {"status": "error", "message": str(e), "found_matches": False, "matched_issues": []}


def get_issue_tracking(issue_id: str) -> Dict[str, Any]:
    """Retrieves real-time tracking timeline, official responses, and worker progress logs for an issue."""
    try:
        tracking = supabase_service.get_issue_tracking(issue_id)
        if not tracking:
            return {"status": "not_found", "message": f"No tracking timeline found for issue ID {issue_id}."}

        updates_list = []
        for u in tracking.get("updates", []):
            if isinstance(u, dict):
                updates_list.append({
                    "id": u.get("id"),
                    "status": str(u.get("status", "")),
                    "description": u.get("description"),
                    "created_at": str(u.get("created_at", ""))
                })
            else:
                updates_list.append({
                    "id": getattr(u, "id", None),
                    "status": u.status.value if hasattr(u.status, "value") else str(u.status),
                    "description": getattr(u, "description", ""),
                    "created_at": u.created_at.isoformat() if hasattr(u.created_at, "isoformat") else str(u.created_at)
                })

        resp_list = []
        for r in tracking.get("responses", []):
            if isinstance(r, dict):
                resp_list.append({
                    "official_response": r.get("official_response"),
                    "simplified_response": r.get("simplified_response"),
                    "visibility": r.get("visibility", "public"),
                    "created_at": str(r.get("created_at", ""))
                })
            else:
                resp_list.append({
                    "official_response": getattr(r, "official_response", ""),
                    "simplified_response": getattr(r, "simplified_response", None),
                    "visibility": getattr(r, "visibility", "public"),
                    "created_at": r.created_at.isoformat() if hasattr(r.created_at, "isoformat") else str(r.created_at)
                })

        return {
            "status": "success",
            "issue_id": tracking.get("issue_id", issue_id),
            "current_status": str(tracking.get("status", "reported")),
            "title": tracking.get("title", "Civic Issue"),
            "area": tracking.get("area", "Mysuru"),
            "updates": updates_list,
            "responses": resp_list,
            "source_type": "database",
            "source_label": f"Live Progress Timeline for Issue #{issue_id[:8]}"
        }
    except Exception as e:
        logger.error(f"Error in get_issue_tracking: {e}")
        return {"status": "error", "message": str(e)}


def get_area_issues(area: str) -> Dict[str, Any]:
    """Retrieves live civic issues reported in a specific Mysuru locality (e.g. Gokulam, Kuvempunagar)."""
    try:
        area_clean = (area or "").strip()
        is_citywide = not area_clean or area_clean.lower() in ("all", "mysuru", "mysore", "city-wide", "city")
        all_issues = supabase_service.list_civic_issues(status="all", limit=50)

        if is_citywide:
            results = [_serialize_issue_summary(i) for i in all_issues[:10]]
            return {
                "status": "success",
                "area": "Mysuru",
                "scope": "city_wide",
                "count": len(results),
                "issues": results,
                "source_type": "database",
                "source_label": "Live Reports across Mysuru"
            }

        area_low = area_clean.lower()
        area_matches = [
            i for i in all_issues
            if area_low in (i.area or "").lower()
            or (i.area or "").lower() in area_low
            or area_low in (i.landmark or "").lower()
        ]
        results = [_serialize_issue_summary(i) for i in area_matches]
        city_wide_fallback = [_serialize_issue_summary(i) for i in all_issues[:6]] if not results else []

        return {
            "status": "success",
            "area": area_clean,
            "scope": "area" if results else "city_wide_fallback",
            "count": len(results),
            "issues": results,
            "city_wide_issues": city_wide_fallback,
            "source_type": "database",
            "source_label": f"Live Reports in {area_clean}, Mysuru" if results else "Live Reports across Mysuru"
        }
    except Exception as e:
        logger.error(f"Error in get_area_issues: {e}")
        return {"status": "error", "message": str(e), "issues": []}


def get_issue_priority(issue_id: str) -> Dict[str, Any]:
    """Retrieves the factual mathematical factors contributing to an issue's 0-100 priority score."""
    try:
        issue = supabase_service.get_issue_detail(issue_id)
        if not issue:
            return {"status": "not_found", "message": f"No issue found with ID {issue_id}."}

        accidents = issue.accident_reports_count or 0
        injuries = issue.injuries_count or 0
        factors_dict = (issue.priority_details or {}).get("factors", {}) if isinstance(issue.priority_details, dict) else {}

        return {
            "status": "success",
            "issue_id": issue.id,
            "title": issue.title,
            "category": issue.category,
            "area": issue.area,
            "priority_score": issue.priority_score,
            "priority_level": issue.priority_level.value if hasattr(issue.priority_level, "value") else str(issue.priority_level),
            "factors": {
                "support_count": issue.support_count,
                "complaints_count": issue.complaints_count,
                "accidents_count": accidents,
                "injuries_count": injuries,
                "evidence_count": issue.evidence_count,
                "score_breakdown": factors_dict
            },
            "source_type": "database",
            "source_label": f"Priority Factors for Issue #{issue_id[:8]}"
        }
    except Exception as e:
        logger.error(f"Error in get_issue_priority: {e}")
        return {"status": "error", "message": str(e)}


# ====================================================================
# 2. WORKER TOOLS (Worker & Corporation Authorized)
# ====================================================================

def get_assigned_issues(worker_id: str) -> Dict[str, Any]:
    """Retrieves all tasks / work orders assigned to the authenticated field worker."""
    try:
        tasks = supabase_service.list_worker_tasks(worker_id=worker_id)
        results = []
        for t in tasks:
            results.append({
                "assignment_id": t.id,
                "issue_id": t.issue_id,
                "title": t.title,
                "description": t.description,
                "category": t.category,
                "area": t.area,
                "landmark": t.landmark,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                "priority_level": t.priority_level.value if hasattr(t.priority_level, "value") else str(t.priority_level),
                "priority_score": t.priority_score,
                "assigned_at": t.assigned_at.isoformat() if hasattr(t.assigned_at, "isoformat") else str(t.assigned_at),
                "instructions": t.instructions,
                "priority_directive": t.priority_directive,
                "target_deadline": t.target_deadline,
                "required_action": t.required_action
            })
        return {
            "status": "success",
            "worker_id": worker_id,
            "count": len(results),
            "tasks": results,
            "source_type": "database",
            "source_label": f"Worker Operations Queue ({len(results)} Assigned Tasks)"
        }
    except Exception as e:
        logger.error(f"Error in get_assigned_issues: {e}")
        return {"status": "error", "message": str(e), "tasks": []}


def get_worker_issue(issue_id: str, worker_id: str) -> Dict[str, Any]:
    """Retrieves full operational task details for a worker's assigned issue."""
    try:
        task = supabase_service.get_worker_task_detail(task_id_or_issue_id=issue_id, worker_id=worker_id)
        if not task:
            return {"status": "not_found", "message": f"No assigned task found for issue ID {issue_id}."}

        return {
            "status": "success",
            "task": {
                "assignment_id": task.id,
                "issue_id": task.issue_id,
                "title": task.title,
                "description": task.description,
                "category": task.category,
                "area": task.area,
                "landmark": task.landmark,
                "status": task.status.value if hasattr(task.status, "value") else str(task.status),
                "priority_level": task.priority_level.value if hasattr(task.priority_level, "value") else str(task.priority_level),
                "priority_score": task.priority_score,
                "assigned_at": task.assigned_at.isoformat() if hasattr(task.assigned_at, "isoformat") else str(task.assigned_at),
                "instructions": task.instructions,
                "priority_directive": task.priority_directive,
                "target_deadline": task.target_deadline,
                "required_action": task.required_action,
                "evidence_count": len(task.citizen_photos or []) + len(task.worker_photos or [])
            },
            "source_type": "database",
            "source_label": f"Assigned Work Order #{issue_id[:8]}"
        }
    except Exception as e:
        logger.error(f"Error in get_worker_issue: {e}")
        return {"status": "error", "message": str(e)}


def get_issue_evidence(issue_id: str) -> Dict[str, Any]:
    """Retrieves photos, media URLs, and inspection evidence submitted for an issue."""
    try:
        detail = supabase_service.get_issue_detail(issue_id)
        results = []
        for e in detail.evidence or []:
            if isinstance(e, dict):
                results.append({
                    "id": e.get("id"),
                    "storage_path": e.get("storage_path"),
                    "file_type": e.get("file_type", "image/jpeg"),
                    "description": e.get("description"),
                    "created_at": str(e.get("created_at", ""))
                })
        return {
            "status": "success",
            "issue_id": issue_id,
            "count": len(results),
            "evidence": results,
            "source_type": "database",
            "source_label": f"Field Photo Evidence for Issue #{issue_id[:8]}"
        }
    except Exception as e:
        logger.error(f"Error in get_issue_evidence: {e}")
        return {"status": "error", "message": str(e), "evidence": []}


# ====================================================================
# 3. CORPORATION TOOLS (Corporation Officials Only)
# ====================================================================

def get_priority_issues(limit: int = 10) -> Dict[str, Any]:
    """Retrieves the highest-priority civic issues across Mysuru ranked by deterministic urgency score."""
    try:
        issues_list = supabase_service.list_corporation_issues(sort="priority", limit=limit)
        results = []
        crit_count = 0
        high_count = 0

        for item in issues_list:
            p_level = item.priority_level.value if hasattr(item.priority_level, "value") else str(item.priority_level)
            if p_level == "critical":
                crit_count += 1
            elif p_level == "high":
                high_count += 1

            results.append({
                "id": item.id,
                "title": item.title,
                "category": item.category,
                "area": item.area,
                "landmark": item.landmark,
                "priority_score": item.priority_score,
                "priority_level": p_level,
                "status": item.status.value if hasattr(item.status, "value") else str(item.status),
                "support_count": item.support_count,
                "complaints_count": item.complaints_count,
                "accidents_count": item.accident_reports_count,
                "injuries_count": item.injuries_count
            })

        return {
            "status": "success",
            "count": len(results),
            "critical_count": crit_count,
            "high_count": high_count,
            "issues": results,
            "source_type": "database",
            "source_label": f"MCC Priority Triage Queue ({crit_count} Critical, {high_count} High)"
        }
    except Exception as e:
        logger.error(f"Error in get_priority_issues: {e}")
        return {"status": "error", "message": str(e), "issues": []}


def get_issue_statistics(department: Optional[str] = None, area: Optional[str] = None) -> Dict[str, Any]:
    """Retrieves high-level municipal statistics on issues, status breakdown, and priority metrics."""
    try:
        area_clean = None if not area or area.strip().lower() in ("all", "mysuru", "mysore", "mysuru city-wide") else area.strip()
        dept_clean = None if not department or department.strip().lower() in ("all", "general") else department.strip()
        stats = supabase_service.get_corporation_dashboard_stats(department=dept_clean, area=area_clean)
        analytics = supabase_service.get_corporation_analytics()
        return {
            "status": "success",
            "scope_area": area_clean or "Mysuru City-Wide",
            "total_issues": stats.total_active_issues,
            "total_active_issues": stats.total_active_issues,
            "critical_issues": stats.critical_issues,
            "high_priority_issues": stats.high_priority_issues,
            "in_progress": stats.in_progress_issues,
            "resolved": stats.resolved_issues,
            "total_unresolved": stats.total_unresolved,
            "avg_resolution_hours": analytics.avg_resolution_hours,
            "active_workers": len(stats.worker_workloads or []),
            "priority_breakdown": analytics.by_priority,
            "status_breakdown": analytics.by_status,
            "category_breakdown": analytics.by_category,
            "source_type": "database",
            "source_label": f"MCC Official Analytics ({area_clean or 'City-Wide'})"
        }
    except Exception as e:
        logger.error(f"Error in get_issue_statistics: {e}")
        return {"status": "error", "message": str(e)}


def get_worker_assignments(department: Optional[str] = None) -> Dict[str, Any]:
    """Retrieves the list of active field crews, their assigned departments, locations, and workloads."""
    try:
        workers = supabase_service.list_workers(department=department)
        results = []
        for w in workers:
            results.append({
                "id": w.id,
                "full_name": w.full_name,
                "department": w.department,
                "area": w.area,
                "worker_status": w.worker_status,
                "phone": w.phone,
                "active_tasks_count": w.active_tasks_count or 0
            })
        return {
            "status": "success",
            "count": len(results),
            "workers": results,
            "source_type": "database",
            "source_label": f"Field Crew Directory ({len(results)} Workers)"
        }
    except Exception as e:
        logger.error(f"Error in get_worker_assignments: {e}")
        return {"status": "error", "message": str(e), "workers": []}


def get_corroboration_data(issue_id: str) -> Dict[str, Any]:
    """Retrieves multi-source corroboration metrics and independent citizen reports for an issue."""
    try:
        detail = supabase_service.get_corporation_issue_detail(issue_id)
        if not detail:
            return {"status": "not_found", "message": f"No issue found with ID {issue_id}."}

        complaints_summary = detail.complaints_summary or {}
        corrob = detail.corroboration_details or {}

        return {
            "status": "success",
            "issue_id": detail.id,
            "title": detail.title,
            "area": detail.area,
            "total_supporters": detail.support_count,
            "independent_complaints_count": detail.complaints_count,
            "evidence_photos_count": len(detail.evidence or []),
            "corroboration_level": detail.corroboration_level,
            "corroboration_details": corrob,
            "complaints_summary": complaints_summary,
            "source_type": "database",
            "source_label": f"Community Corroboration for Issue #{issue_id[:8]}"
        }
    except Exception as e:
        logger.error(f"Error in get_corroboration_data: {e}")
        return {"status": "error", "message": str(e)}
