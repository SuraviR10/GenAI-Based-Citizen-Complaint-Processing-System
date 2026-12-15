"""
CivicConnect AI — Main Chatbot Service
Coordinates multi-turn conversation memory, Groq LLM tool calling (Function Calling),
knowledge base retrieval (RAG), and offline database-grounded generation across
Citizen, Worker, and Corporation modules in English, Kannada, and Hindi.
"""

import json
import re
import uuid
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, timezone

from app.config import settings
from app.auth import AuthUser
from app.ai.tool_registry import ToolRegistry
from app.ai.rag_service import rag_service
from app.ai.response_validator import ResponseValidator
from app.prompts import get_prompt

logger = logging.getLogger("civicconnect.ai.chatbot_service")


class ConversationMemory:
    """In-memory session conversation store keyed by conversation_id."""
    def __init__(self, max_history_per_session: int = 10):
        self.sessions: Dict[str, List[Dict[str, Any]]] = {}
        self.max_history = max_history_per_session

    def get_history(self, conversation_id: str) -> List[Dict[str, Any]]:
        return self.sessions.get(conversation_id, [])

    def add_message(self, conversation_id: str, role: str, content: str, name: Optional[str] = None):
        if conversation_id not in self.sessions:
            self.sessions[conversation_id] = []
        msg = {"role": role, "content": content}
        if name:
            msg["name"] = name
        self.sessions[conversation_id].append(msg)
        if len(self.sessions[conversation_id]) > self.max_history * 2:
            self.sessions[conversation_id] = self.sessions[conversation_id][-self.max_history * 2:]

    def clear(self, conversation_id: str):
        if conversation_id in self.sessions:
            del self.sessions[conversation_id]


class ChatbotService:
    def __init__(self):
        self.memory = ConversationMemory()
        self._groq_client = None
        self._rate_limit_until: float = 0.0

    @property
    def groq_client(self):
        if not self._groq_client and settings.is_groq_configured:
            try:
                from groq import Groq
                self._groq_client = Groq(api_key=settings.GROQ_API_KEY, max_retries=0, timeout=15.0)
            except Exception as e:
                logger.warning(f"Could not initialize Groq client: {e}")
        return self._groq_client

    def chat(
        self,
        message: str,
        user: AuthUser,
        conversation_id: Optional[str] = None,
        language: Optional[str] = None,
        context: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Main entry point for role-aware, database-grounded chat interaction.
        """
        conv_id = conversation_id or str(uuid.uuid4())
        target_lang = language or user.preferred_language or "English"
        role = user.role or "citizen"
        user_area = user.area or "Gokulam"

        # 1. Guardrail: Check for non-civic input
        if ResponseValidator.is_non_civic_query(message):
            res = ResponseValidator.format_non_civic_response(target_lang)
            res["conversation_id"] = conv_id
            self.memory.add_message(conv_id, "user", message)
            self.memory.add_message(conv_id, "assistant", res["message"])
            return res

        # 2. Add user message to history
        self.memory.add_message(conv_id, "user", message)

        # 3. Check if Groq LLM with Tool Calling is available (skip brief cooldown after 429)
        now_ts = datetime.now(timezone.utc).timestamp()
        if settings.is_groq_configured and self.groq_client and now_ts >= self._rate_limit_until:
            try:
                return self._chat_with_groq_tool_calling(
                    message=message,
                    user=user,
                    conversation_id=conv_id,
                    language=target_lang,
                    context=context
                )
            except Exception as e:
                if "429" in str(e) or "rate_limit" in str(e).lower():
                    self._rate_limit_until = datetime.now(timezone.utc).timestamp() + 60.0
                logger.error(f"Error in Groq tool calling execution: {e}. Falling back to grounded heuristic engine.")

        # 4. Fallback: Direct Tool Execution & Grounded Generation
        return self._chat_with_direct_tool_execution(
            message=message,
            user=user,
            conversation_id=conv_id,
            language=target_lang,
            context=context
        )

    def _chat_with_groq_tool_calling(
        self,
        message: str,
        user: AuthUser,
        conversation_id: str,
        language: str,
        context: Optional[str]
    ) -> Dict[str, Any]:
        """Executes full Groq function / tool calling loop with live database tools."""
        client = self.groq_client
        permitted_tools = ToolRegistry.get_tools_for_role(user.role)

        # Pre-retrieve relevant MCC knowledge documents (RAG) and live area snapshot for grounded context
        rag_docs = rag_service.retrieve_relevant_knowledge(message, top_k=2, threshold=0.18)
        rag_block = ""
        executed_tool_results: List[Dict[str, Any]] = []
        if rag_docs:
            rag_snippets = "\n".join([f"- [{d['title']}]: {d['content']}" for d in rag_docs])
            rag_block = f"\nRELEVANT MCC KNOWLEDGE BASE (RAG):\n{rag_snippets}\n"
            executed_tool_results.append({
                "status": "success",
                "source_type": "rag_knowledge_base",
                "source_label": f"MCC Guideline: {rag_docs[0]['title']}"
            })

        resolved_ward = user.area or "Gokulam"
        area_snapshot_block = ""
        try:
            area_snap = ToolRegistry.execute_tool("get_area_issues", {"area": resolved_ward}, user.id, user.role, resolved_ward)
            snap_issues = area_snap.get("issues") or area_snap.get("city_wide_issues") or []
            if snap_issues:
                snap_lines = "\n".join([
                    f"- {i['title']} (Area: {i.get('area', resolved_ward)}, Status: {i['status']}, Priority: {i['priority_level']} {i['priority_score']}/100, Supporters: {i['support_count']}, ID: {i['id']})"
                    for i in snap_issues[:6]
                ])
                scope_note = f"in {resolved_ward}" if area_snap.get("issues") else f"across Mysuru (0 exact matches in {resolved_ward})"
                area_snapshot_block = f"\nLIVE DATABASE SNAPSHOT ({scope_note}):\n{snap_lines}\n"
        except Exception:
            pass

        context_line = f"Current UI Context / Page: {context}\n" if context else ""
        system_instruction = (
            f"You are the CivicConnect AI Assistant for Mysuru City Corporation (MCC).\n"
            f"Role: {user.role.upper()} | Name: {user.full_name or 'Resident'} | Ward: {resolved_ward} | Language: {language}\n"
            f"{context_line}"
            f"{rag_block}"
            f"{area_snapshot_block}\n"
            f"OPERATING RULES:\n"
            f"1. Call tools for live data whenever needed (`get_area_issues`, `search_issues`, `get_my_complaints`, `get_issue_tracking`, `get_assigned_issues`, `get_priority_issues`, `get_issue_statistics`).\n"
            f"2. When the user says 'our area', 'my area', 'here', or 'local', always treat it as Ward '{resolved_ward}' — NEVER pass literal strings like 'our area' to tools.\n"
            f"3. ZERO HALLUCINATION: Only cite IDs, titles, counts, and statuses from tools, the live snapshot, or RAG context. CivicConnect AI web portal IS the reporting tool (direct users to 'Report a Problem', NEVER invent external websites or Play Store apps).\n"
            f"4. Answer ANY civic question directly and helpfully in {language} (English, Kannada, or Hindi). Do NOT repeat generic greetings.\n"
            f"5. Always begin area/ward issue lists with a clear header naming the ward/locality (e.g., {resolved_ward} / ಗೋಕುಲಂ / गोकुलम when applicable).\n"
            f"6. Format as short bullets or paragraphs. NEVER use Markdown tables (| ... |).\n"
        )

        messages_payload: List[Dict[str, Any]] = [{"role": "system", "content": system_instruction}]
        
        # Add conversation history (keep last 4 turns to stay compact)
        for m in self.memory.get_history(conversation_id)[-4:]:
            messages_payload.append(m)

        raw_text = ""

        # Execute up to 2 tool-calling iterations cleanly
        for step in range(2):
            response = client.chat.completions.create(
                messages=messages_payload,
                model=settings.GROQ_MODEL,
                tools=permitted_tools,
                tool_choice="auto",
                temperature=0.2
            )
            response_msg = response.choices[0].message

            if response_msg.tool_calls:
                messages_payload.append({
                    "role": "assistant",
                    "content": response_msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}"
                            }
                        }
                        for tc in response_msg.tool_calls
                    ]
                })

                for tc in response_msg.tool_calls:
                    fn_name = tc.function.name
                    try:
                        fn_args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                    except Exception:
                        fn_args = {}

                    tool_output = ToolRegistry.execute_tool(
                        tool_name=fn_name,
                        arguments=fn_args,
                        user_id=user.id,
                        user_role=user.role,
                        user_area=user.area
                    )
                    executed_tool_results.append(tool_output)

                    messages_payload.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": fn_name,
                        "content": json.dumps(tool_output, ensure_ascii=False)
                    })
            else:
                raw_text = response_msg.content or ""
                break

        # If loop ended after tool calls without a final text response, synthesize now without tools
        if not raw_text and executed_tool_results:
            final_response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=messages_payload,
                temperature=0.2
            )
            raw_text = final_response.choices[0].message.content or ""

        if not raw_text.strip():
            return self._chat_with_direct_tool_execution(
                message=message,
                user=user,
                conversation_id=conversation_id,
                language=language,
                context=context
            )

        # Validate and structure response
        result = ResponseValidator.sanitize_and_build_actions(
            raw_message=raw_text,
            role=user.role,
            language=language,
            tool_results=executed_tool_results,
            conversation_id=conversation_id
        )

        # Save assistant answer to memory
        self.memory.add_message(conversation_id, "assistant", result["message"])
        return result

    def _chat_with_direct_tool_execution(
        self,
        message: str,
        user: AuthUser,
        conversation_id: str,
        language: str,
        context: Optional[str]
    ) -> Dict[str, Any]:
        """
        Offline / Preview Mode Engine:
        Directly determines intent, executes the relevant live tool from ToolRegistry,
        and generates an authentic, database-grounded response in English, Kannada, or Hindi.
        """
        q = message.lower().strip()
        role_clean = (user.role or "citizen").lower()
        user_area = user.area or "Gokulam"
        executed_tool_results: List[Dict[str, Any]] = []

        # -------------------------------------------------------------
        # Intent A: Worker Tasks, Priority Task & Inspection Guidelines
        # -------------------------------------------------------------
        if role_clean == "worker" and any(k in q for k in ("photo", "inspection", "guideline", "protocol", "complete", "ಫೋಟೋ", "ತಪಾಸಣೆ", "फोटो", "निरीक्षण")):
            rag_res = ToolRegistry.execute_tool("get_help_information", {"query": "field worker inspection photo"}, user.id, user.role, user.area)
            executed_tool_results.append(rag_res)
            if "kannada" in language.lower():
                msg = (
                    "ಫೀಲ್ಡ್ ವರ್ಕರ್ ತಪಾಸಣೆ ಮತ್ತು ಫೋಟೋ ಮಾರ್ಗಸೂಚಿ:\n"
                    "1. ಸ್ಥಳಕ್ಕೆ ತಲುಪಿದಾಗ ಸ್ಥಿತಿಯನ್ನು 'Inspection' ಗೆ ಬದಲಿಸಿ ಮೊದಲು ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.\n"
                    "2. ದುರಸ್ತಿ ನಡೆಯುತ್ತಿರುವಾಗ 'In Progress' ಟಿಪ್ಪಣಿಗಳನ್ನು ದಾಖಲಿಸಿ.\n"
                    "3. ಕೆಲಸ ಮುಗಿದ ನಂತರ 'Completed' ಮಾಡಿ ಸ್ಪಷ್ಟವಾದ ನಂತರದ ಫೋಟೋಗಳನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."
                )
            elif "hindi" in language.lower():
                msg = (
                    "फील्ड वर्कर निरीक्षण और फोटो दिशानिर्देश:\n"
                    "1. स्थल पर पहुंचकर स्थिति को 'Inspection' पर सेट करें और मरम्मत से पहले के फोटो अपलोड करें।\n"
                    "2. मरम्मत के दौरान 'In Progress' प्रगति नोट्स दर्ज करें।\n"
                    "3. कार्य पूरा होने पर स्पष्ट बाद के फोटो के साथ 'Completed' सबमिट करें।"
                )
            else:
                msg = (
                    "Field Worker Inspection & Photo Guidelines:\n"
                    "• Phase 1 (Inspection): On arrival, set status to 'Inspection' and upload clear before-repair photos.\n"
                    "• Phase 2 (In Progress): Record repair notes (asphalt work, pipe replacement, or drain clearing).\n"
                    "• Phase 3 (Completed): Upload clear after-repair proof photos and completion notes."
                )

        elif role_clean == "worker" and any(k in q for k in ("task", "work", "assigned", "priority", "highest", "ಕಾರ್ಯ", "ಕೆಲಸ", "काम", "कार्य")):
            tool_res = ToolRegistry.execute_tool("get_assigned_issues", {}, user.id, user.role, user.area)
            executed_tool_results.append(tool_res)
            tasks = tool_res.get("tasks", [])
            if "priority" in q or "highest" in q or "urgent" in q:
                tasks = sorted(tasks, key=lambda x: x.get("priority_score", 0), reverse=True)

            if tasks:
                task_items_en = "\n".join([f"• {t['title']} ({t['area']}) — Status: {t['status']}, Priority: {t['priority_level'].upper()} ({t['priority_score']}/100)" for t in tasks[:5]])
                task_items_kn = "\n".join([f"• {t['title']} ({t['area']}) — ಸ್ಥಿತಿ: {t['status']}, ಆದ್ಯತೆ: {t['priority_level'].upper()}" for t in tasks[:5]])
                task_items_hi = "\n".join([f"• {t['title']} ({t['area']}) — स्थिति: {t['status']}, प्राथमिकता: {t['priority_level'].upper()}" for t in tasks[:5]])

                if "kannada" in language.lower():
                    msg = f"ಮೈಸೂರು ಪಾಲಿಕೆ (MCC) ಲೈವ್ ಕಾರ್ಯಗಳು ({len(tasks)} ನಿಯೋಜಿತ):\n\n{task_items_kn}"
                elif "hindi" in language.lower():
                    msg = f"मैसूर नगर निगम (MCC) सक्रिय कार्य ({len(tasks)} आवंटित):\n\n{task_items_hi}"
                else:
                    msg = f"Your Assigned MCC Tasks ({len(tasks)} total):\n\n{task_items_en}"
            else:
                if "kannada" in language.lower():
                    msg = "ನಿಮ್ಮ ಸರದಿಯಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಬಾಕಿ ಕೆಲಸಗಳಿಲ್ಲ."
                elif "hindi" in language.lower():
                    msg = "आपकी कार्य सूची में वर्तमान में कोई लंबित कार्य नहीं है।"
                else:
                    msg = "You currently have no pending tasks assigned in your queue."

        # -------------------------------------------------------------
        # Intent B: Corporation Crew Assignments, Triage & Statistics
        # -------------------------------------------------------------
        elif role_clean == "corporation" and any(k in q for k in ("crew", "worker", "roster", "staff", "ಸಿಬ್ಬಂದಿ", "ಕೆಲಸಗಾರ", "कार्यकर्ता")):
            crew_res = ToolRegistry.execute_tool("get_worker_assignments", {}, user.id, user.role, user.area)
            executed_tool_results.append(crew_res)
            workers = crew_res.get("workers", [])
            if workers:
                w_lines = "\n".join([f"• {w['full_name']} — {w['department']} ({w.get('area') or 'Mysuru'}), Status: {w['worker_status']}, Active Tasks: {w['active_tasks_count']}" for w in workers[:6]])
                msg = f"Active Mysuru Field Crew Roster ({len(workers)} workers):\n\n{w_lines}"
            else:
                msg = "No field crew records are currently available."

        elif role_clean == "corporation" and any(k in q for k in ("statistic", "summary", "city-wide", "count", "breakdown", "analytics", "ಸಂಖ್ಯೆ", "ವರದಿ", "सांख्यिकी", "आंकड़े")):
            stat_res = ToolRegistry.execute_tool("get_issue_statistics", {}, user.id, user.role, user.area)
            executed_tool_results.append(stat_res)

            total_count = stat_res.get("total_active_issues", 0)
            crit_count = stat_res.get("critical_issues", 0)
            high_count = stat_res.get("high_priority_issues", 0)
            in_prog = stat_res.get("in_progress", 0)
            resolved = stat_res.get("resolved", 0)
            active_workers = stat_res.get("active_workers", 0)
            by_cat = stat_res.get("category_breakdown", {})
            cat_str = ", ".join([f"{k}: {v}" for k, v in list(by_cat.items())[:4]]) or "N/A"

            if "kannada" in language.lower():
                msg = (
                    f"ಮೈಸೂರು ನಗರದ ಒಟ್ಟು ಅಂಕಿಅಂಶಗಳು:\n"
                    f"• ಸಕ್ರಿಯ ಸಮಸ್ಯೆಗಳು: {total_count} (Critical: {crit_count}, High: {high_count})\n"
                    f"• ಪ್ರಗತಿಯಲ್ಲಿ: {in_prog} | ಪರಿಹರಿಸಲಾಗಿದೆ: {resolved}\n"
                    f"• ಸಕ್ರಿಯ ಸಿಬ್ಬಂದಿ: {active_workers}\n"
                    f"• ವಿಭಾಗವಾರು: {cat_str}"
                )
            elif "hindi" in language.lower():
                msg = (
                    f"मैसूर शहर-व्यापी नागरिक सांख्यिकी:\n"
                    f"• सक्रिय मामले: {total_count} (Critical: {crit_count}, High: {high_count})\n"
                    f"• प्रगति पर: {in_prog} | हल किए गए: {resolved}\n"
                    f"• सक्रिय कार्यकर्ता: {active_workers}\n"
                    f"• श्रेणीवार: {cat_str}"
                )
            else:
                msg = (
                    f"Mysuru City-Wide Civic Statistics:\n"
                    f"• Active Issues: {total_count} ({crit_count} Critical, {high_count} High priority)\n"
                    f"• In Progress: {in_prog} | Resolved: {resolved} | Field Workers: {active_workers}\n"
                    f"• Category Breakdown: {cat_str}"
                )

        elif role_clean == "corporation" and any(k in q for k in ("triage", "priority", "critical", "backlog", "ಆದ್ಯತೆ", "ಬಾಕಿ", "ವಾರ್ಡ್", "प्राथमिकता")):
            tool_res = ToolRegistry.execute_tool("get_priority_issues", {"limit": 5}, user.id, user.role, user.area)
            executed_tool_results.append(tool_res)

            issues = tool_res.get("issues", [])
            crit_count = tool_res.get("critical_count", 0)
            high_count = tool_res.get("high_count", 0)

            top_iss_str_en = "\n".join([f"• {i['title']} ({i['area']}) — Score: {i['priority_score']}/100 ({i['priority_level'].upper()}), Status: {i['status']}" for i in issues[:4]])
            top_iss_str_kn = "\n".join([f"• {i['title']} ({i['area']}) — ಅಂಕ: {i['priority_score']}, ಸ್ಥಿತಿ: {i['status']}" for i in issues[:4]])
            top_iss_str_hi = "\n".join([f"• {i['title']} ({i['area']}) — स्कोर: {i['priority_score']}, स्थिति: {i['status']}" for i in issues[:4]])

            if "kannada" in language.lower():
                msg = f"ತುರ್ತು ಆದ್ಯತಾ ಟ್ರಯೇಜ್ ಪಟ್ಟಿ ({crit_count} Critical, {high_count} High):\n\n{top_iss_str_kn}"
            elif "hindi" in language.lower():
                msg = f"प्राथमिकता ट्राइएज कतार ({crit_count} Critical, {high_count} High):\n\n{top_iss_str_hi}"
            else:
                msg = f"MCC Priority Triage Queue ({crit_count} Critical, {high_count} High):\n\n{top_iss_str_en}"

        # -------------------------------------------------------------
        # Intent C: User Complaints & Tracking ("Show my complaints")
        # -------------------------------------------------------------
        elif any(k in q for k in ("my complaint", "my report", "i reported", "i filed", "my submission", "ನನ್ನ ದೂರು", "ನನ್ನ ವರದಿ", "मेरी शिकायत", "मेरे रिपोर्ट")):
            tool_res = ToolRegistry.execute_tool("get_my_complaints", {}, user.id, user.role, user.area)
            executed_tool_results.append(tool_res)
            complaints = tool_res.get("complaints", [])

            if complaints:
                cmp_str_en = "\n".join([f"• #{c['complaint_id'][:8]}: {c['description']} ({c['area']}) — Status: {c['status']}" for c in complaints[:4]])
                cmp_str_kn = "\n".join([f"• #{c['complaint_id'][:8]}: {c['description']} ({c['area']}) — ಸ್ಥಿತಿ: {c['status']}" for c in complaints[:4]])
                cmp_str_hi = "\n".join([f"• #{c['complaint_id'][:8]}: {c['description']} ({c['area']}) — स्थिति: {c['status']}" for c in complaints[:4]])

                if "kannada" in language.lower():
                    msg = f"ನೀವು ಮೈಸೂರು ಪಾಲಿಕೆಗೆ ಸಲ್ಲಿಸಿರುವ ಒಟ್ಟು {len(complaints)} ದೂರುಗಳು:\n\n{cmp_str_kn}"
                elif "hindi" in language.lower():
                    msg = f"आपके द्वारा मैसूर नगर निगम में दर्ज कुल {len(complaints)} शिकायतें:\n\n{cmp_str_hi}"
                else:
                    msg = f"You have {len(complaints)} registered complaint(s) in CivicConnect:\n\n{cmp_str_en}"
            else:
                if "kannada" in language.lower():
                    msg = "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ದೂರುಗಳು ದಾಖಲಾಗಿಲ್ಲ. ಹೊಸ ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಲು 'Report a Problem' ಕ್ಲಿಕ್ ಮಾಡಿ."
                elif "hindi" in language.lower():
                    msg = "आपके खाते में अभी कोई शिकायत दर्ज नहीं है। नई शिकायत के लिए 'Report a Problem' पर क्लिक करें।"
                else:
                    msg = "You haven't reported any complaints yet (or please sign in to view your account history). Click 'Report a Problem' to file a new issue."

        # -------------------------------------------------------------
        # Intent D: Supported Issues ("Which problems do I support?")
        # -------------------------------------------------------------
        elif "support" in q and ("my" in q or "i support" in q or "ನಾನು ಬೆಂಬಲಿಸಿದ" in q or "मेरे समर्थित" in q):
            tool_res = ToolRegistry.execute_tool("get_my_supported_issues", {}, user.id, user.role, user.area)
            executed_tool_results.append(tool_res)
            supported = tool_res.get("supported_issues", [])

            if supported:
                sup_str_en = "\n".join([f"• {s['title']} ({s['area']}) — Supporters: {s['support_count']}, Status: {s['status']}" for s in supported[:4]])
                sup_str_kn = "\n".join([f"• {s['title']} ({s['area']}) — ಒಟ್ಟು ಬೆಂಬಲಿಗರು: {s['support_count']}, ಸ್ಥಿತಿ: {s['status']}" for s in supported[:4]])
                sup_str_hi = "\n".join([f"• {s['title']} ({s['area']}) — कुल समर्थक: {s['support_count']}, स्थिति: {s['status']}" for s in supported[:4]])

                if "kannada" in language.lower():
                    msg = f"ನೀವು ಬೆಂಬಲ ನೀಡಿರುವ {len(supported)} ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳು:\n\n{sup_str_kn}"
                elif "hindi" in language.lower():
                    msg = f"आपके द्वारा समर्थित {len(supported)} सार्वजनिक समस्याएं:\n\n{sup_str_hi}"
                else:
                    msg = f"You are currently supporting {len(supported)} civic issue(s):\n\n{sup_str_en}"
            else:
                if "kannada" in language.lower():
                    msg = "ನೀವು ಇನ್ನೂ ಯಾವುದೇ ಸಮಸ್ಯೆಗೆ ಬೆಂಬಲ ನೀಡಿಲ್ಲ. ನಿಮ್ಮ ಬಡಾವಣೆಯ ಸಮಸ್ಯೆಗಳಿಗೆ ಬೆಂಬಲ ನೀಡಲು 'Explore Community Issues' ನೋಡಿ."
                elif "hindi" in language.lower():
                    msg = "आपने अभी तक किसी समस्या का समर्थन नहीं किया है।"
                else:
                    msg = "You are not currently supporting any civic issues. Explore local issues to add your support."

        # -------------------------------------------------------------
        # Intent E: Area / Ward / "Problems in Our Area" / General Issue Listing Queries
        # -------------------------------------------------------------
        elif (
            re.search(r"\b(here|near|ward|local|neighborhood|locality)\b", q)
            or any(k in q for k in (
                "our area", "my area", "this area", "in area", "nearby", "near me",
                "issues in", "problems in",
                "what problems", "what are the problems", "what issues", "what are the issues",
                "problems issued", "issues issued", "reported issues", "reported problems",
                "active issues", "open issues", "all issues", "all problems", "current issues",
                "show issues", "show problems", "list issues", "list problems",
                "gokulam", "kuvempunagar", "vijayanagar", "hebbal", "jayalakshmipuram",
                "saraswathipuram", "nazarbad", "jp nagar", "vontikoppal", "dattagalli",
                "yadavagiri", "bannimantap", "siddhartha", "chamundipuram",
                "ಪ್ರದೇಶ", "ಹತ್ತಿರ", "ಬಡಾವಣೆ", "ಸಮಸ್ಯೆಗಳ", "क्षेत्र", "पास", "समस्याएं"
            ))
        ):
            target_area = user_area
            if any(k in q for k in ("all issues", "all problems", "across mysuru", "across mysore", "whole city", "city wide", "city-wide")):
                target_area = "Mysuru"
            else:
                for known_area in (
                    "Gokulam", "Kuvempunagar", "Vijayanagar", "Hebbal", "Jayalakshmipuram",
                    "Saraswathipuram", "Nazarbad", "JP Nagar", "Vontikoppal", "Dattagalli",
                    "Yadavagiri", "Bannimantap", "Siddhartha Layout", "Chamundipuram"
                ):
                    if known_area.lower() in q:
                        target_area = known_area
                        break

            tool_res = ToolRegistry.execute_tool("get_area_issues", {"area": target_area}, user.id, user.role, user.area)
            executed_tool_results.append(tool_res)
            issues = tool_res.get("issues", [])
            fallback_issues = tool_res.get("city_wide_issues", [])

            if issues:
                area_iss_en = "\n".join([f"• {i['title']} ({i.get('area', target_area)}) — Priority: {i['priority_level'].upper()} ({i['priority_score']}/100), Supporters: {i['support_count']}, Status: {i['status']}" for i in issues[:6]])
                area_iss_kn = "\n".join([f"• {i['title']} — ಆದ್ಯತೆ: {i['priority_level'].upper()}, ಬೆಂಬಲಿಗರು: {i['support_count']}, ಸ್ಥಿತಿ: {i['status']}" for i in issues[:6]])
                area_iss_hi = "\n".join([f"• {i['title']} — प्राथमिकता: {i['priority_level'].upper()}, समर्थक: {i['support_count']}, स्थिति: {i['status']}" for i in issues[:6]])

                if "kannada" in language.lower():
                    msg = f"{target_area} (ಮೈಸೂರು) ಲೈವ್ ವರದಿಗಳು ({len(issues)} ಸಮಸ್ಯೆಗಳು ದಾಖಲಾಗಿವೆ):\n\n{area_iss_kn}"
                elif "hindi" in language.lower():
                    msg = f"{target_area} (मैसूर) लाइव रिपोर्ट ({len(issues)} समस्याएं दर्ज):\n\n{area_iss_hi}"
                else:
                    msg = f"Live Civic Issues in {target_area}, Mysuru ({len(issues)} reported):\n\n{area_iss_en}"
            elif fallback_issues:
                fb_en = "\n".join([f"• {i['title']} ({i.get('area', 'Mysuru')}) — Priority: {i['priority_level'].upper()}, Status: {i['status']}" for i in fallback_issues[:5]])
                fb_kn = "\n".join([f"• {i['title']} ({i.get('area', 'Mysuru')}) — ಆದ್ಯತೆ: {i['priority_level'].upper()}, ಸ್ಥಿತಿ: {i['status']}" for i in fallback_issues[:5]])
                fb_hi = "\n".join([f"• {i['title']} ({i.get('area', 'Mysuru')}) — प्राथमिकता: {i['priority_level'].upper()}, स्थिति: {i['status']}" for i in fallback_issues[:5]])

                if "kannada" in language.lower():
                    msg = f"{target_area} ನಲ್ಲಿ ಪ್ರಸ್ತುತ ನೇರ ಸಮಸ್ಯೆಗಳಿಲ್ಲ. ಮೈಸೂರಿನ ಇತರೆ ಸಕ್ರಿಯ ಸಮಸ್ಯೆಗಳು:\n\n{fb_kn}"
                elif "hindi" in language.lower():
                    msg = f"{target_area} में कोई सीधा मामला नहीं मिला। मैसूर की अन्य सक्रिय समस्याएं:\n\n{fb_hi}"
                else:
                    msg = f"No open issues are tagged directly in {target_area} right now. Here are recent active issues across Mysuru:\n\n{fb_en}"
            else:
                if "kannada" in language.lower():
                    msg = f"{target_area} ನಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಬಾಕಿ ಸಮಸ್ಯೆಗಳಿಲ್ಲ. ಹೊಸ ಸಮಸ್ಯೆ ಕಂಡರೆ ವರದಿ ಮಾಡಿ."
                elif "hindi" in language.lower():
                    msg = f"{target_area} में वर्तमान में कोई खुली समस्या नहीं है।"
                else:
                    msg = f"No open civic issues are currently reported in {target_area}, Mysuru."

        # -------------------------------------------------------------
        # Intent F: Priority Calculation (RAG) vs Issue Critical Explanation
        # -------------------------------------------------------------
        elif any(k in q for k in ("priority", "critical", "score", "ಆದ್ಯತೆ", "ಅಂಕ", "प्राथमिकता")):
            is_formula_question = any(k in q for k in ("how", "calculate", "formula", "criteria", "ಹೇಗೆ", "कैसे"))
            if is_formula_question:
                rag_res = ToolRegistry.execute_tool("get_help_information", {"query": "how is the priority score calculated"}, user.id, user.role, user.area)
                executed_tool_results.append(rag_res)
                docs = rag_res.get("knowledge_documents", [])
                if "kannada" in language.lower():
                    msg = "ಆದ್ಯತಾ ಅಂಕ (Priority Score 0-100): ಸಾರ್ವಜನಿಕ ಸುರಕ್ಷತೆ (0-25), ಅಪಘಾತಗಳು (0-20), ಗಾಯಗಳು (0-15), ಸಮುದಾಯದ ಬೆಂಬಲ (0-15), ಬಾಕಿ ಅವಧಿ (0-10), ಫೋಟೋ ಪುರಾವೆ (0-10) ಮತ್ತು ವರ್ಗದ ಅಪಾಯ (0-5) ಆಧಾರದ ಮೇಲೆ ಗಣಿತೀಯವಾಗಿ ಲೆಕ್ಕಹಾಕಲಾಗುತ್ತದೆ."
                elif "hindi" in language.lower():
                    msg = "प्राथमिकता स्कोर (0-100): आधारभूत गंभीरता (0-25), दुर्घटनाएं (0-20), चोटें (0-15), नागरिक समर्थन (0-15), अवधि (0-10), फोटो प्रमाण (0-10) और श्रेणी जोखिम (0-5) के गणितीय सूत्र से तय होता है।"
                else:
                    msg = docs[0]["content"] if docs else "Priority Score (0-100) is computed deterministically from 7 factors: baseline severity, accidents, injuries, community support, duration, photo evidence, and category risk."
            else:
                search_res = ToolRegistry.execute_tool("search_issues", {"query": ""}, user.id, user.role, user.area)
                executed_tool_results.append(search_res)
                issues = sorted(search_res.get("issues", []), key=lambda x: x.get("priority_score", 0), reverse=True)

                if issues:
                    top_i = issues[0]
                    p_res = ToolRegistry.execute_tool("get_issue_priority", {"issue_id": top_i["id"]}, user.id, user.role, user.area)
                    executed_tool_results.append(p_res)
                    factors = p_res.get("factors", {})

                    if "kannada" in language.lower():
                        msg = (
                            f"ಆದ್ಯತೆಯ ಲೆಕ್ಕಾಚಾರ — {top_i['title']} ({top_i['area']}):\n"
                            f"• ಪ್ರಸ್ತುತ ಮಟ್ಟ: {top_i['priority_level'].upper()} ({top_i['priority_score']}/100)\n"
                            f"• ನಾಗರಿಕರ ಬೆಂಬಲ: {factors.get('support_count', 0)} ಬೆಂಬಲಿಗರು\n"
                            f"• ಅಪಘಾತಗಳು: {factors.get('accidents_count', 0)} | ಗಾಯಗಳು: {factors.get('injuries_count', 0)}\n\n"
                            f"ಈ ಅಂಕವನ್ನು ಸುರಕ್ಷತಾ ಅಪಾಯ ಮತ್ತು ಸಮುದಾಯದ ಬೆಂಬಲದ ಗಣಿತೀಯ ಸೂತ್ರದಿಂದ ನಿರ್ಧರಿಸಲಾಗಿದೆ."
                        )
                    elif "hindi" in language.lower():
                        msg = (
                            f"प्राथमिकता विश्लेषण — {top_i['title']} ({top_i['area']}):\n"
                            f"• स्तर: {top_i['priority_level'].upper()} ({top_i['priority_score']}/100)\n"
                            f"• नागरिक समर्थन: {factors.get('support_count', 0)} समर्थक\n"
                            f"• दुर्घटनाएं: {factors.get('accidents_count', 0)} | चोटें: {factors.get('injuries_count', 0)}\n\n"
                            f"यह स्कोर वास्तविक सुरक्षा जोखिम और नागरिक समर्थन के गणितीय सूत्र पर आधारित है।"
                        )
                    else:
                        msg = (
                            f"Priority Factors for '{top_i['title']}' ({top_i['area']}):\n"
                            f"• Priority Level: {top_i['priority_level'].upper()} (Score: {top_i['priority_score']}/100)\n"
                            f"• Community Support: {factors.get('support_count', 0)} verified supporters across {factors.get('complaints_count', 1)} report(s)\n"
                            f"• Reported Accidents: {factors.get('accidents_count', 0)} | Injuries: {factors.get('injuries_count', 0)}\n\n"
                            f"CivicConnect AI computes priority deterministically from safety hazards and community corroboration."
                        )
                else:
                    rag_res = ToolRegistry.execute_tool("get_help_information", {"query": "how priority score calculated"}, user.id, user.role, user.area)
                    executed_tool_results.append(rag_res)
                    msg = "Priority Score (0-100): Computed deterministically using baseline severity, accident reports, injuries, community support volume, duration, and photo evidence."

        # -------------------------------------------------------------
        # Intent G: Topic / Category Search vs Incident Duplicate Check
        # -------------------------------------------------------------
        elif any(kw in q for kw in (
            "pothole", "road", "leak", "water", "garbage", "trash", "waste",
            "drain", "sewage", "light", "streetlight", "wire", "electricity",
            "tree", "hazard", "completed", "resolved", "in progress", "pending",
            "ಗುಂಡಿ", "ನೀರು", "ಕಸ", "ರಸ್ತೆ", "गड्ढे", "कचरा", "सड़क", "पानी"
        )):
            is_reporting_incident = (
                any(p in q for p in ("there is", "i saw", "i noticed", "spotted", "opposite ", "behind ", "next to ", "report this", "new report"))
                and not any(w in q for w in ("what", "which", "any", "are there", "how many", "show", "list", "status", "issues", "problems"))
            )
            if not is_reporting_incident:
                search_res = ToolRegistry.execute_tool("search_issues", {"query": message}, user.id, user.role, user.area)
                executed_tool_results.append(search_res)
                found = search_res.get("issues", [])
                if found:
                    lines = "\n".join([f"• {i['title']} ({i['area']}) — Priority: {i['priority_level'].upper()}, Status: {i['status']}, Supporters: {i['support_count']}" for i in found[:5]])
                    if "kannada" in language.lower():
                        msg = f"ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಸಂಬಂಧಿಸಿದ ಲೈವ್ ಸಮಸ್ಯೆಗಳು ({len(found)}):\n\n{lines}"
                    elif "hindi" in language.lower():
                        msg = f"आपके प्रश्न से संबंधित लाइव समस्याएं ({len(found)}):\n\n{lines}"
                    else:
                        msg = f"Matching Live Civic Issues ({len(found)} found):\n\n{lines}"
                else:
                    msg = f"No live issues currently match '{message.strip()}' in Mysuru. You can submit a new report via 'Report a Problem'."
            else:
                sim_res = ToolRegistry.execute_tool("find_similar_issues", {"complaint_text": message, "area": user_area}, user.id, user.role, user.area)
                executed_tool_results.append(sim_res)
                matches = sim_res.get("matched_issues", [])

                if matches:
                    top_m = matches[0]
                    if "kannada" in language.lower():
                        msg = (
                            f"ನಾವು {top_m['area']} ನಲ್ಲಿ ಇದೇ ರೀತಿಯ ಸಮಸ್ಯೆಯನ್ನು ಪತ್ತೆಹಚ್ಚಿದ್ದೇವೆ:\n\n"
                            f"📌 '{top_m['title']}'\n"
                            f"• ಸ್ಥಿತಿ: {top_m['status']} | ಆದ್ಯತೆ: {top_m['priority_level'].upper()}\n"
                            f"• ಬೆಂಬಲಿಗರು: {top_m['support_count']} ಜನರು\n\n"
                            f"ನಕಲಿ ಟಿಕೆಟ್ ಸೃಷ್ಟಿಸದೆ ಪಾಲಿಕೆಯ ಗಮನ ಸೆಳೆಯಲು ನೀವು ಈ ಸಮಸ್ಯೆಗೆ ಬೆಂಬಲ ನೀಡಬಹುದು."
                        )
                    elif "hindi" in language.lower():
                        msg = (
                            f"हमें {top_m['area']} में मिलती-जुलती समस्या मिली है:\n\n"
                            f"📌 '{top_m['title']}'\n"
                            f"• स्थिति: {top_m['status']} | प्राथमिकता: {top_m['priority_level'].upper()}\n"
                            f"• समर्थक: {top_m['support_count']} नागरिक\n\n"
                            f"डुप्लिकेट टिकट बनाए बिना आप इस समस्या का समर्थन कर सकते हैं।"
                        )
                    else:
                        msg = (
                            f"We found a closely related existing civic problem in {top_m['area']}:\n\n"
                            f"📌 '{top_m['title']}'\n"
                            f"• Current Status: {top_m['status']} | Priority: {top_m['priority_level'].upper()}\n"
                            f"• Community Supporters: {top_m['support_count']} residents\n\n"
                            f"Would you like to support this existing issue or report a separate problem?"
                        )
                else:
                    if "kannada" in language.lower():
                        msg = f"{user_area} ನಲ್ಲಿ ಯಾವುದೇ ನಿಕಟ ಸಮಸ್ಯೆಯು ಕಂಡುಬಂದಿಲ್ಲ. ನೀವು 'Report a Problem' ಮೂಲಕ ಹೊಸ ವರದಿಯನ್ನು ಸಲ್ಲಿಸಬಹುದು."
                    elif "hindi" in language.lower():
                        msg = f"{user_area} में कोई मिलता-जुलता मामला नहीं मिला। आप 'Report a Problem' पर क्लिक करके नई रिपोर्ट दर्ज कर सकते हैं।"
                    else:
                        msg = f"I couldn't find a matching existing problem in {user_area}. Would you like to create a new report?"

        # -------------------------------------------------------------
        # Intent H: Greetings, Status Overview & RAG Knowledge Base Q&A
        # -------------------------------------------------------------
        elif any(re.search(rf"\b{g}\b", q) for g in ("hi", "hello", "hey", "namaste", "namaskara")) or any(p in q for p in ("who are you", "what can you do", "help me")):
            if "kannada" in language.lower():
                msg = f"ನಮಸ್ಕಾರ {user.full_name or 'ನಾಗರಿಕರೇ'}! ನಾನು ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆ (MCC) ಸಿವಿಕ್‌ಕನೆಕ್ಟ್ AI ಸಹಾಯಕ. {user_area} ದ ಲೈವ್ ಸಮಸ್ಯೆಗಳು, ನಿಮ್ಮ ದೂರುಗಳ ಸ್ಥಿತಿ, ಅಥವಾ ಹೊಸ ದೂರು ದಾಖಲಿಸುವ ಬಗ್ಗೆ ಕೇಳಿ."
            elif "hindi" in language.lower():
                msg = f"नमस्ते {user.full_name or 'नागरिक'}! मैं मैसूर नगर निगम (MCC) सिविककनेक्ट AI सहायक हूँ। {user_area} की लाइव समस्याओं, आपकी शिकायतों की स्थिति या नई रिपोर्ट दर्ज करने के बारे में पूछें।"
            else:
                msg = (
                    f"Hello {user.full_name or 'Resident'}! I can help you with live Mysuru City Corporation (MCC) updates:\n"
                    f"• Ask 'What are the problems in our area?' for active issues in {user_area}\n"
                    f"• Ask about specific topics (water, roads, streetlights, garbage)\n"
                    f"• Check your submitted complaints, tracking status, or priority rules"
                )

        else:
            rag_res = ToolRegistry.execute_tool("get_help_information", {"query": message}, user.id, user.role, user.area)
            docs = rag_res.get("knowledge_documents", []) if rag_res else []
            if not docs and any(w in q for w in ("how", "rule", "policy", "charter", "sla", "timeline", "report", "support", "upvote", "triage", "guide", "explain")):
                docs = rag_service.retrieve_relevant_knowledge(message, top_k=2, threshold=0.14)

            is_live_data_q = any(w in q for w in ("what", "which", "how many", "status", "list", "show", "issue", "problem", "complaint", "happen", "update", "recent", "latest"))
            if is_live_data_q:
                search_res = ToolRegistry.execute_tool("search_issues", {"query": message, "area": None}, user.id, user.role, user.area)
                matched_issues = search_res.get("issues", []) if search_res else []
                if matched_issues:
                    executed_tool_results.append(search_res)
                    lines = "\n".join([f"• {i['title']} ({i['area']}) — {i['priority_level'].upper()}, Status: {i['status']}" for i in matched_issues[:5]])
                    if "kannada" in language.lower():
                        msg = f"ಮೈಸೂರಿನ ಪ್ರಸ್ತುತ ಲೈವ್ ಸಮಸ್ಯೆಗಳು ({len(matched_issues)}):\n\n{lines}"
                    elif "hindi" in language.lower():
                        msg = f"मैसूर की वर्तमान लाइव समस्याएं ({len(matched_issues)}):\n\n{lines}"
                    else:
                        msg = f"Current Live Civic Issues in Mysuru ({len(matched_issues)} found):\n\n{lines}"
                elif docs:
                    executed_tool_results.append(rag_res)
                    msg = f"**{docs[0]['title']}**\n\n{docs[0]['content']}"
                else:
                    msg = f"No matching civic issues were found for '{message.strip()}'. Try asking about {user_area} issues, road potholes, water leaks, or how to report a problem."
            elif docs:
                executed_tool_results.append(rag_res)
                top_doc = docs[0]
                msg = f"**{top_doc['title']}**\n\n{top_doc['content']}"
            else:
                area_res = ToolRegistry.execute_tool("get_area_issues", {"area": user_area}, user.id, user.role, user.area)
                executed_tool_results.append(area_res)
                area_list = area_res.get("issues") or area_res.get("city_wide_issues") or []
                if area_list and ("kannada" not in language.lower() and "hindi" not in language.lower()):
                    preview = "\n".join([f"• {i['title']} ({i.get('area', user_area)}) — {i['status']}" for i in area_list[:3]])
                    msg = (
                        f"Here is the latest overview for {user_area}, Mysuru:\n\n{preview}\n\n"
                        f"You can also ask me about a specific topic (water, roads, garbage), your complaints, or priority scoring."
                    )
                elif "kannada" in language.lower():
                    msg = f"ನಮಸ್ಕಾರ {user.full_name or 'ನಾಗರಿಕರೇ'}! {user_area} ದ ಲೈವ್ ಸಮಸ್ಯೆಗಳು, ದೂರು ಸಲ್ಲಿಕೆ ('Report a Problem'), ಆದ್ಯತಾ ಲೆಕ್ಕಾಚಾರ ಅಥವಾ ಕಾಮಗಾರಿ ಪ್ರಗತಿ ಬಗ್ಗೆ ನೀವು ನಿರ್ದಿಷ್ಟ ಪ್ರಶ್ನೆ ಕೇಳಬಹುದು."
                elif "hindi" in language.lower():
                    msg = f"नमस्ते {user.full_name or 'नागरिक'}! आप {user_area} की लाइव समस्याओं, शिकायत दर्ज करने ('Report a Problem'), प्राथमिकता स्कोर या कार्य प्रगति के बारे में पूछ सकते हैं।"
                else:
                    msg = (
                        f"I can help with Mysuru Municipal Corporation (MCC) services in {user_area}:\n"
                        f"• Ask about live issues in your area (e.g. 'What problems are in our area?')\n"
                        f"• Check your submitted complaints or priority scores\n"
                        f"• Ask how to report a problem, support an issue, or check MCC timelines"
                    )

        result = ResponseValidator.sanitize_and_build_actions(
            raw_message=msg,
            role=user.role,
            language=language,
            tool_results=executed_tool_results,
            conversation_id=conversation_id
        )

        self.memory.add_message(conversation_id, "assistant", result["message"])
        return result


chatbot_service = ChatbotService()
