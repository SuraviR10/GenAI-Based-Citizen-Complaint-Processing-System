"""
CivicConnect AI — Tool Registry & Authorization Engine
Defines Groq tool calling schemas (JSON Function definitions), role permissions,
and executes tool functions with strict parameter and permission enforcement.
"""

import json
import logging
from typing import Dict, List, Any, Optional
from app.ai import tools
from app.ai.rag_service import rag_service

logger = logging.getLogger("civicconnect.ai.tool_registry")

# ====================================================================
# 1. GROQ TOOL CALLING SCHEMAS (JSON FUNCTION SPECIFICATIONS)
# ====================================================================

CITIZEN_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_my_complaints",
            "description": "Retrieves the authenticated citizen's submitted complaints and their live resolution statuses.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_supported_issues",
            "description": "Retrieves all civic issues that the authenticated citizen has upvoted / supported.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue",
            "description": "Gets full details for a specific civic issue ID including supporters count, priority score, and complaints count.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the civic issue"}
                },
                "required": ["issue_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_issues",
            "description": "Search Mysuru civic issues by keyword, ward, or category.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": ["string", "null"], "description": "Search keyword (optional)"},
                    "area": {"type": ["string", "null"], "description": "Mysuru ward e.g. Gokulam, Vijayanagar (optional)"},
                    "category": {"type": ["string", "null"], "description": "Civic category (optional)"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "find_similar_issues",
            "description": "Check for duplicate nearby civic issues using semantic embeddings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "complaint_text": {"type": "string", "description": "Problem description"},
                    "area": {"type": ["string", "null"], "description": "Mysuru locality (optional)"},
                    "landmark": {"type": ["string", "null"], "description": "Nearby landmark (optional)"}
                },
                "required": ["complaint_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue_tracking",
            "description": "Retrieves the real-time timeline, updates from workers, and official municipal statements for an issue.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the civic issue"}
                },
                "required": ["issue_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_area_issues",
            "description": "Retrieves active civic issues in a specific Mysuru neighborhood or ward.",
            "parameters": {
                "type": "object",
                "properties": {
                    "area": {"type": "string", "description": "Mysuru locality name (e.g. Gokulam, Kuvempunagar, Vijayanagar, Hebbal)"}
                },
                "required": ["area"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue_priority",
            "description": "Retrieves the factual accident reports, injury counts, supporter numbers, and duration contributing to an issue's priority score.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the civic issue"}
                },
                "required": ["issue_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_help_information",
            "description": "Searches MCC guidelines, complaint procedures, priority scoring criteria, and FAQs via knowledge retrieval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Civic help or policy question"}
                },
                "required": ["query"]
            }
        }
    }
]

WORKER_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_assigned_issues",
            "description": "Retrieves all work orders and repair tasks currently assigned to the authenticated field worker.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_worker_issue",
            "description": "Retrieves detailed operational specifications and location coordinates for an assigned work order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the assigned issue"}
                },
                "required": ["issue_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue_evidence",
            "description": "Retrieves photo evidence, inspection photos, and citizen attachments for an issue.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the civic issue"}
                },
                "required": ["issue_id"]
            }
        }
    }
]

CORPORATION_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_priority_issues",
            "description": "Get top priority civic issues ranked by 0-100 urgency score.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": ["integer", "null"], "description": "Number of issues (default 5)"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_issue_statistics",
            "description": "Get Mysuru municipal issue counts, priority breakdown, and resolution metrics.",
            "parameters": {
                "type": "object",
                "properties": {
                    "department": {"type": ["string", "null"], "description": "Department filter (optional)"},
                    "area": {"type": ["string", "null"], "description": "Ward filter (omit for city-wide)"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_worker_assignments",
            "description": "Get active field crews, departments, locations, and workloads.",
            "parameters": {
                "type": "object",
                "properties": {
                    "department": {"type": ["string", "null"], "description": "Department filter (optional)"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_corroboration_data",
            "description": "Retrieves multi-source corroboration metrics and independent citizen reports for an issue.",
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {"type": "string", "description": "The unique ID of the civic issue"}
                },
                "required": ["issue_id"]
            }
        }
    }
]


# ====================================================================
# 2. ROLE-BASED TOOL PERMISSION REGISTRY
# ====================================================================

_RELATIVE_AREA_ALIASES = {
    "", "our area", "my area", "this area", "local", "local area",
    "here", "nearby", "current area", "your area", "neighborhood",
    "locality", "ward", "same area", "around me", "near me"
}
_CITYWIDE_AREA_ALIASES = {"all", "mysuru", "mysore", "city", "city-wide", "citywide", "everywhere"}


def _resolve_area_argument(area: Optional[str], user_area: Optional[str], allow_citywide: bool = False) -> Optional[str]:
    cleaned = (area or "").strip()
    low = cleaned.lower()
    if low in _CITYWIDE_AREA_ALIASES:
        return None if allow_citywide else (user_area or "Mysuru")
    if low in _RELATIVE_AREA_ALIASES:
        return user_area or "Gokulam"
    return cleaned


class ToolRegistry:
    @classmethod
    def get_tools_for_role(cls, role: str) -> List[Dict[str, Any]]:
        """Returns the permitted Groq tool schemas for the given role."""
        role_clean = (role or "citizen").lower()
        
        # Base tools available to everyone
        permitted = list(CITIZEN_TOOL_SCHEMAS)
        
        if role_clean in ("worker", "corporation"):
            permitted.extend(WORKER_TOOL_SCHEMAS)
            
        if role_clean == "corporation":
            permitted.extend(CORPORATION_TOOL_SCHEMAS)
            
        return permitted

    @classmethod
    def execute_tool(
        cls,
        tool_name: str,
        arguments: Dict[str, Any],
        user_id: str,
        user_role: str,
        user_area: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Executes a tool function with verified role authorization and parameter injection.
        """
        role_clean = (user_role or "citizen").lower()
        logger.info(f"Executing tool '{tool_name}' for user {user_id} (Role: {role_clean})")

        # -------------------------------------------------------------
        # Citizen Permitted Tools
        # -------------------------------------------------------------
        if tool_name == "get_my_complaints":
            return tools.get_my_complaints(user_id=user_id)

        elif tool_name == "get_my_supported_issues":
            return tools.get_my_supported_issues(user_id=user_id)

        elif tool_name == "get_issue":
            issue_id = arguments.get("issue_id")
            if not issue_id:
                return {"status": "error", "message": "issue_id parameter is required"}
            return tools.get_issue(issue_id=issue_id)

        elif tool_name == "search_issues":
            query = arguments.get("query") or ""
            raw_area = arguments.get("area")
            area = _resolve_area_argument(raw_area, user_area, allow_citywide=True) if raw_area else None
            category = arguments.get("category")
            return tools.search_issues(query=query, area=area, category=category)

        elif tool_name == "find_similar_issues":
            complaint_text = arguments.get("complaint_text", "")
            area = _resolve_area_argument(arguments.get("area"), user_area, allow_citywide=True) or user_area
            landmark = arguments.get("landmark")
            return tools.find_similar_issues(complaint_text=complaint_text, area=area, landmark=landmark)

        elif tool_name == "get_issue_tracking":
            issue_id = arguments.get("issue_id")
            if not issue_id:
                return {"status": "error", "message": "issue_id parameter is required"}
            return tools.get_issue_tracking(issue_id=issue_id)

        elif tool_name == "get_area_issues":
            area = _resolve_area_argument(arguments.get("area"), user_area, allow_citywide=False) or user_area or "Gokulam"
            return tools.get_area_issues(area=area)

        elif tool_name == "get_issue_priority":
            issue_id = arguments.get("issue_id")
            if not issue_id:
                return {"status": "error", "message": "issue_id parameter is required"}
            return tools.get_issue_priority(issue_id=issue_id)

        elif tool_name == "get_help_information":
            query = arguments.get("query", "")
            docs = rag_service.retrieve_relevant_knowledge(query=query)
            return {
                "status": "success",
                "query": query,
                "count": len(docs),
                "knowledge_documents": docs,
                "source_type": "rag_knowledge_base",
                "source_label": "MCC Citizen Charter & Municipal Guidelines"
            }

        # -------------------------------------------------------------
        # Worker Tools (Worker & Corporation Authorized)
        # -------------------------------------------------------------
        elif tool_name in ("get_assigned_issues", "get_worker_issue", "get_issue_evidence"):
            if role_clean not in ("worker", "corporation"):
                logger.warning(f"Unauthorized tool call '{tool_name}' by citizen user {user_id}")
                return {
                    "status": "unauthorized",
                    "message": "Access denied. This operational tool is restricted to authorized field workers and municipal officials."
                }

            if tool_name == "get_assigned_issues":
                return tools.get_assigned_issues(worker_id=user_id)
            elif tool_name == "get_worker_issue":
                issue_id = arguments.get("issue_id")
                return tools.get_worker_issue(issue_id=issue_id, worker_id=user_id)
            elif tool_name == "get_issue_evidence":
                issue_id = arguments.get("issue_id")
                return tools.get_issue_evidence(issue_id=issue_id)

        # -------------------------------------------------------------
        # Corporation Tools (Corporation Officials Only)
        # -------------------------------------------------------------
        elif tool_name in ("get_priority_issues", "get_issue_statistics", "get_worker_assignments", "get_corroboration_data"):
            if role_clean != "corporation":
                logger.warning(f"Unauthorized corporation tool call '{tool_name}' by role {role_clean}")
                return {
                    "status": "unauthorized",
                    "message": "Access denied. This tool is restricted to Mysuru City Corporation officials."
                }

            if tool_name == "get_priority_issues":
                limit = int(arguments.get("limit") or 5)
                return tools.get_priority_issues(limit=limit)
            elif tool_name == "get_issue_statistics":
                department = arguments.get("department")
                area = arguments.get("area")
                return tools.get_issue_statistics(department=department, area=area)
            elif tool_name == "get_worker_assignments":
                department = arguments.get("department")
                return tools.get_worker_assignments(department=department)
            elif tool_name == "get_corroboration_data":
                issue_id = arguments.get("issue_id")
                return tools.get_corroboration_data(issue_id=issue_id)

        # Unknown Tool
        return {
            "status": "error",
            "message": f"Unknown or unrecognized tool '{tool_name}'."
        }
