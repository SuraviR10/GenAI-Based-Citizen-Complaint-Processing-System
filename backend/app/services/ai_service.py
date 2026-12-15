import json
import logging
import re
from typing import Dict, Any, List, Optional
from groq import Groq
from app.config import settings
from app.prompts import get_prompt
from app.models.ai import (
    ComplaintAnalysisRequest,
    ComplaintAnalysisResponse,
    FollowUpRequest,
    FollowUpQuestion,
    FollowUpResponse,
    ResponseSimplificationRequest,
    ResponseSimplificationResponse,
    CivicConsolidationRequest,
    CivicConsolidationResponse,
    ImageObservationRequest,
    ImageObservationResponse,
    TranslationRequest,
    TranslationResponse,
    ComplaintEnhanceRequest,
    ComplaintEnhanceResponse,
    OfficialResponseDraftRequest,
    OfficialResponseDraftResponse,
    WardBriefingRequest,
    WardBriefingResponse
)

logger = logging.getLogger("civicconnect.ai_service")

class AIService:
    """
    Central AI service orchestrator for CivicConnect.
    Directs natural language processing, complaint classification,
    triage severity calculation, deduplication matching, and bureaucratic simplification.
    """

    def __init__(self):
        self._groq_client = None

    @property
    def groq_client(self) -> Groq:
        if self._groq_client is None and settings.is_groq_configured:
            self._groq_client = Groq(api_key=settings.GROQ_API_KEY)
        return self._groq_client

    def analyze_complaint(self, req: ComplaintAnalysisRequest) -> ComplaintAnalysisResponse:
        """
        Processes a natural language civic complaint.
        Extracts structured entities, civic category, normalized title,
        safety indicators, and severity score (1-5).
        """
        # If Groq is not configured or in testing fallback mode
        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_analyze(req)

        client = self.groq_client
        system_prompt = get_prompt("complaint_analysis")

        user_content = (
            f"Original Complaint: \"{req.original_text}\"\n"
            f"User Declared Language: {req.language}\n"
            f"User Declared Area: {req.area}\n"
            f"User Declared Landmark: {req.landmark}\n"
            f"User Reported Accident: {req.accident_reported}\n"
            f"Accident Description: {req.accident_description}\n"
            f"Reported Duration: {req.duration}\n"
        )

        try:
            chat_completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            raw_json = chat_completion.choices[0].message.content
            parsed = json.loads(raw_json)

            is_civic = bool(parsed.get("is_civic_issue", True))
            rejection_reason = parsed.get("rejection_reason")
            category = parsed.get("category") or "Roads & Footpaths"
            problem_title = parsed.get("problem_title") or "Civic Complaint Reported"
            normalized_text = parsed.get("normalized_text") or req.original_text
            detected_lang = parsed.get("detected_language") or req.language or "English"
            area = parsed.get("area") or req.area or "Local Area"
            landmark = parsed.get("landmark") or req.landmark
            safety_concern = bool(parsed.get("safety_concern", req.accident_reported))
            severity_score = int(parsed.get("severity_score", 3))
            suggested_priority = parsed.get("suggested_priority") or ("high" if safety_concern else "medium")
            accidents_count = int(parsed.get("reported_accidents_count", 1 if req.accident_reported else 0))
            duration = parsed.get("estimated_duration") or req.duration or "not_sure"
            missing = parsed.get("missing_critical_info") or []

            return ComplaintAnalysisResponse(
                is_civic_issue=is_civic,
                rejection_reason=rejection_reason,
                category=category,
                problem_title=problem_title,
                normalized_text=normalized_text,
                detected_language=detected_lang,
                area=area,
                landmark=landmark,
                safety_concern=safety_concern,
                severity_score=severity_score,
                suggested_priority=suggested_priority,
                reported_accidents_count=accidents_count,
                estimated_duration=duration,
                missing_critical_info=missing,
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Groq AI call failed: {e}. Falling back to heuristic engine.")
            return self._heuristic_analyze(req)

    def _heuristic_analyze(self, req: ComplaintAnalysisRequest) -> ComplaintAnalysisResponse:
        """Intelligent rule-based fallback when Groq credentials are not yet configured."""
        text_clean = (req.original_text or "").strip()
        text_lower = text_clean.lower()

        # Non-civic pattern detection (greetings without civic keywords are rejected by `not has_civic_term`)
        non_civic_patterns = [
            r"\b(girlfriend|boyfriend|love story|breakup|dating|marry|husband|wife|divorce|crush)\b",
            r"\b(homework|essay on|write code|python script|solve this math|2\+2|calculate|exam|algebra)\b",
            r"\b(restaurant food|ordered pizza|burger|zomato|swiggy|uber eats|movie review|cricket score|buy bitcoin|crypto|stock market|soup was cold)\b",
            r"\b(iphone|android|smartphone|phone screen|display screen|screen cracked|screen replacement|cracked screen|mobile charger|charger|wifi router|pc gaming|playstation|xbox|netflix|youtube channel|laptop)\b",
            r"\b(buy car|sell bike|flipkart delivery|amazon parcel|courier delay|shoes|clothes|online delivery|shopping|delivery order)\b",
            r"(ಪಿಜ್ಜಾ|ಆರ್ಡರ್|ಹೋಟೆಲ್|ಜೊಮ್ಯಾಟೊ|ಸ್ವಿಗ್ಗಿ|ಮೊಬೈಲ್|ಲ್ಯಾಪ್‌ಟಾಪ್|ಚಾರ್ಜರ್|ಸ್ಕ್ರೀನ್|ಫೋನ್|ಸಿನಿಮಾ|ಹಾಡು|ಹಲೋ|ಹೇಗಿದ್ದೀರಾ)",
            r"(पिज़्ज़ा|ऑर्डर|होटल|ज़ोमैटो|स्वीगी|मोबाइल|लैपटॉप|चार्जर|स्क्रीन|फोन|सिनेमा|गाना|नमस्ते|कैसे हो|क्रिकेट|शॉपिंग|डिलीवर)"
        ]

        # Gibberish & repetition checks
        cleaned_chars = re.sub(r"[^a-zA-Z]", "", text_lower)
        is_too_short = len(text_clean) < 6 or len(text_clean.split()) < 2
        is_repetitive = len(set(text_lower.replace(" ", ""))) < 4
        is_gibberish = bool(cleaned_chars and (
            re.search(r"(.)\1{3,}", text_lower) or # e.g. aaaaa, zzzz
            re.search(r"[bcdfghjklmnpqrstvwxyz]{6,}", text_lower) # e.g. dsfghjkl
        ))
        is_pattern_match = any(re.search(pat, text_lower) for pat in non_civic_patterns)

        # Check for positive civic keywords in English, transliterated, Kannada and Hindi
        civic_keywords = [
            # English & Transliteration
            "road", "pothole", "potholes", "street", "footpath", "tar", "asphalt", "crater", "craters", "lane", "khadde", "rasta", "daari",
            "water", "sewage", "drain", "drainage", "pipe", "pipeline", "leak", "leaking", "overflow", "overflowing", "gutter", "manhole", "pani", "neeru",
            "light", "dark", "lamp", "pole", "bulb", "electricity", "wire", "cable", "blackout", "roshni", "deepa", "streetlight", "streetlights",
            "garbage", "trash", "waste", "dump", "dumping", "bin", "bins", "smell", "odor", "kachra", "clean", "debris", "kasavu", "sanitation",
            "hazard", "fire", "danger", "fall", "falling", "tree", "shock", "collapse", "khatra", "accident", "injury", "slip", "traffic",
            "park", "garden", "noise", "pollution", "stray", "mosquito", "fogging", "bbmp", "ward", "corporation", "pavement", "culvert",
            # Native Kannada terms
            "ರಸ್ತೆ", "ಗುಂಡಿ", "ಪಾದಚಾರಿ", "ಹೊಂಡ", "ನೀರು", "ಒಳಚರಂಡಿ", "ಸೋರಿಕೆ", "ಕೊಳವೆ", "ಮ್ಯಾನ್‌ಹೋಲ್", "ದೀಪ", "ಬೆಳಕು", "ಬೀದಿದೀಪ", "ಕತ್ತಲೆ", "ತಂತಿ", "ವಿದ್ಯುತ್", "ಕಸ", "ತ್ಯಾಜ್ಯ", "ವಾಸನೆ", "ನೈರ್ಮಲ್ಯ", "ಅಪಾಯ", "ಅಪಘಾತ", "ಮರ", "ಬಿದ್ದಿದೆ", "ಚರಂಡಿ",
            # Native Hindi terms
            "सड़क", "गड्ढा", "गड्ढे", "फुटपाथ", "रास्ता", "पानी", "सीवेज", "नाली", "लीकेज", "पाइप", "मैनहोल", "जल", "लाइट", "स्ट्रीटलाइट", "बत्ती", "अंधेरा", "बिजली", "तार", "खंभा", "कचरा", "कूड़ा", "गंदगी", "बदबू", "सफाई", "खतरा", "दुर्घटना", "पेड़", "चोट"
        ]
        has_civic_term = any(w in text_lower for w in civic_keywords)

        # Language Detection
        detected_language = req.language or "English"
        if any('\u0c80' <= c <= '\u0cff' for c in text_clean):
            detected_language = "Kannada"
        elif any('\u0900' <= c <= '\u097f' for c in text_clean):
            detected_language = "Hindi"

        # Check for non-civic input rejection
        if is_too_short or is_repetitive or is_gibberish or is_pattern_match or not has_civic_term:
            rejection_msg = (
                "This does not appear to be a civic or municipal infrastructure issue. "
                "CivicConnect AI is dedicated to public problems such as damaged roads, broken streetlights, sewage leaks, "
                "garbage accumulation, and neighborhood hazards. Please describe a municipal problem or contact the appropriate service."
            )
            if detected_language == "Kannada":
                rejection_msg = "ಇದು ಸಾರ್ವಜನಿಕ ಅಥವಾ ಪುರಸಭೆಯ ಸಮಸ್ಯೆಯಾಗಿ ಕಾಣಿಸುತ್ತಿಲ್ಲ. ಸಿವಿಕ್‌ಕನೆಕ್ಟ್ AI ರಸ್ತೆ ಗುಂಡಿ, ಒಳಚರಂಡಿ, ಬೀದಿದೀಪ ಮತ್ತು ಕಸದಂತಹ ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳ ವರದಿಗೆ ಮಾತ್ರ ಮೀಸಲಾಗಿದೆ."
            elif detected_language == "Hindi":
                rejection_msg = "यह कोई नागरिक या नगर निगम से संबंधित समस्या नहीं लग रही है। सिविककनेक्ट AI टूटी सड़कें, स्ट्रीटलाइट, सीवेज और कचरे जैसी सार्वजनिक समस्याओं के समाधान के लिए है।"

            return ComplaintAnalysisResponse(
                is_civic_issue=False,
                rejection_reason=rejection_msg,
                category="Other Civic Issue",
                problem_title="Non-Civic / Invalid Request",
                normalized_text=text_clean,
                detected_language=detected_language,
                area=req.area or "Local Ward",
                landmark=req.landmark,
                safety_concern=False,
                severity_score=1,
                suggested_priority="low",
                reported_accidents_count=0,
                estimated_duration="not_sure",
                missing_critical_info=["Valid municipal or civic problem description"],
                is_fallback=True
            )

        # Category detection
        category = "Other Civic Issue"
        if any(w in text_lower for w in ["pothole", "potholes", "road", "footpath", "asphalt", "crater", "pavement", "tar", "khadde", "rasta", "daari", "ರಸ್ತೆ", "ಗುಂಡಿ", "ಪಾದಚಾರಿ", "ಹೊಂಡ", "सड़क", "गड्ढा", "गड्ढे", "फुटपाथ"]):
            category = "Roads & Footpaths"
        elif any(w in text_lower for w in ["water", "sewage", "drain", "drainage", "pipe", "leak", "overflow", "gutter", "manhole", "pani", "neeru", "ನೀರು", "ಒಳಚರಂಡಿ", "ಸೋರಿಕೆ", "ಚರಂಡಿ", "पानी", "सीवेज", "नाली", "पाइप"]):
            category = "Water & Sewage"
        elif any(w in text_lower for w in ["light", "dark", "lamp", "pole", "bulb", "electricity", "wire", "cable", "blackout", "roshni", "deepa", "streetlight", "ದೀಪ", "ಬೆಳಕು", "ಬೀದಿದೀಪ", "ಕತ್ತಲೆ", "ತಂತಿ", "ವಿದ್ಯುತ್", "लाइट", "स्ट्रीटलाइट", "बत्ती", "अंधेरा", "बिजली"]):
            category = "Street Lighting"
        elif any(w in text_lower for w in ["garbage", "trash", "waste", "dump", "bin", "smell", "odor", "kachra", "clean", "kasavu", "sanitation", "ಕಸ", "ತ್ಯಾಜ್ಯ", "ವಾಸನೆ", "ನೈರ್ಮಲ್ಯ", "कचरा", "कूड़ा", "गंदगी", "बदबू", "सफाई"]):
            category = "Garbage & Sanitation"
        elif any(w in text_lower for w in ["hazard", "fire", "danger", "fall", "tree", "wire", "shock", "collapse", "khatra", "ಅಪಾಯ", "ಅಪಘಾತ", "ಮರ", "खतरा", "दुर्घटना", "पेड़"]):
            category = "Public Safety & Hazards"

        # Safety & Accidents
        safety_words = ["accident", "fall", "injury", "injured", "hospital", "slip", "hit", "crash", "danger", "risk", "ಅಪಘಾತ", "ಅಪಾಯ", "दुर्घटना", "खतरा", "चोट"]
        has_safety = req.accident_reported or any(w in text_lower for w in safety_words)
        accident_count = 1 if req.accident_reported or "accident" in text_lower or "ಅಪಘಾತ" in text_lower or "दुर्घटना" in text_lower else 0

        # Severity Score
        severity = 2
        if category in ["Public Safety & Hazards"]:
            severity = 4
        if has_safety:
            severity = max(severity, 4)
        if req.duration in ["more_than_6_months", "1_to_6_months"]:
            severity = min(severity + 1, 5)

        priority = "low"
        if severity >= 4:
            priority = "critical" if (accident_count > 0 or severity == 5) else "high"
        elif severity == 3:
            priority = "medium"

        # Construct concise problem title
        title_map = {
            "Roads & Footpaths": "Road Surface & Pothole Damage",
            "Water & Sewage": "Water Leakage & Sewage Blockage",
            "Street Lighting": "Street Lighting & Electrical Failure",
            "Garbage & Sanitation": "Garbage & Sanitation Issue",
            "Public Safety & Hazards": "Public Safety Hazard Reported",
            "Parks & Environment": "Park & Environmental Maintenance",
            "Other Civic Issue": "Civic Maintenance Request"
        }
        problem_title = title_map.get(category, "Civic Problem Reported")
        if req.landmark:
            problem_title += f" near {req.landmark}"
        elif req.area:
            problem_title += f" in {req.area}"

        # Build concise normalized summary for long/informal descriptions
        loc_part = f"near {req.landmark}, {req.area}" if req.landmark and req.area else (f"in {req.area}" if req.area else "in the reported area")
        safety_part = " Safety hazard / accident risk reported." if has_safety else ""
        if len(text_clean) > 120:
            snippet = " ".join(text_clean.split()[:18]).rstrip(".,;")
            normalized_summary = f"{category} issue {loc_part}: {snippet}...{safety_part}"
        else:
            normalized_summary = f"{category} issue {loc_part}: {text_clean.rstrip('.')}.{safety_part}"

        return ComplaintAnalysisResponse(
            is_civic_issue=True,
            rejection_reason=None,
            category=category,
            problem_title=problem_title,
            normalized_text=normalized_summary,
            detected_language=detected_language,
            area=req.area or "Gokulam",
            landmark=req.landmark,
            safety_concern=has_safety,
            severity_score=severity,
            suggested_priority=priority,
            reported_accidents_count=accident_count,
            estimated_duration=req.duration or "not_sure",
            missing_critical_info=[],
            is_fallback=True
        )

    def _heuristic_simplify_response(
        self,
        text: str,
        issue_title: Optional[str] = None,
        language: str = "English"
    ) -> ResponseSimplificationResponse:
        """Plain-language fallback that strips legalistic jargon while preserving factual commitments."""
        work_order_match = re.search(r"#([A-Za-z0-9-]+)", text or "")
        timeframe_match = re.search(r"(within\s+\d+\s+(?:hours?|days?|weeks?))", text or "", re.IGNORECASE)
        wo_note = f" (Work Order #{work_order_match.group(1)})" if work_order_match else ""
        timeframe = timeframe_match.group(1) if timeframe_match else "As per regular municipal maintenance schedule"

        lang_lower = (language or "English").lower()
        if "kannada" in lang_lower:
            summary = (
                f"ಪೌರಸಂಸ್ಥೆಯ ತಂಡಗಳು ಈ ಸಮಸ್ಯೆಯನ್ನು ಪರಿಶೀಲಿಸಿವೆ{wo_note}. "
                f"ದುರಸ್ತಿ ಸಿಬ್ಬಂದಿ ಮತ್ತು ಅಗತ್ಯ ಸಾಮಗ್ರಿಗಳನ್ನು ಸ್ಥಳಕ್ಕೆ ನಿಯೋಜಿಸಲಾಗುತ್ತಿದೆ."
            )
            actions = ["ಇಲಾಖೆಯಿಂದ ಸಮಸ್ಯೆ ಪರಿಶೀಲಿಸಲಾಗಿದೆ", "ಕ್ಷೇತ್ರ ದುರಸ್ತಿ ತಂಡ ನಿಯೋಜಿಸಲಾಗಿದೆ"]
            status_meaning = "ಪೌರಸಂಸ್ಥೆಯು ಈ ಕ್ರಮವನ್ನು ಅಧಿಕೃತವಾಗಿ ದಾಖಲಿಸಿದೆ ಮತ್ತು ಕಾಮಗಾರಿ ಪ್ರಗತಿಯಲ್ಲಿದೆ."
        elif "hindi" in lang_lower:
            summary = (
                f"नगर निगम की टीमों ने इस समस्या की समीक्षा कर ली है{wo_note}. "
                f"मरम्मत कार्य के लिए फील्ड टीम और आवश्यक सामग्री भेजी जा रही है।"
            )
            actions = ["विभाग द्वारा समस्या की समीक्षा की गई", "मरम्मत दल को कार्य सौंपा गया"]
            status_meaning = "नगर निगम ने यह आदेश दर्ज कर लिया है और कार्य प्रगति पर है।"
        else:
            time_phrase = f" Work is scheduled to begin {timeframe.lower()}." if timeframe_match else ""
            summary = (
                f"Good news: Municipal engineering teams have reviewed this issue{wo_note} "
                f"and assigned repair crews to address it.{time_phrase}"
            )
            actions = [
                "Issue reviewed by the municipal engineering division",
                f"Repair crew dispatched{wo_note}",
                f"Timeline: {timeframe}" if timeframe_match else "Expected resolution scheduled"
            ]
            status_meaning = "The municipal authority has registered this action and field work is underway."

        return ResponseSimplificationResponse(
            simplified_summary=summary,
            key_action_points=actions,
            estimated_timeframe=timeframe,
            current_status_meaning=status_meaning,
            is_fallback=True
        )

    def _heuristic_follow_up(
        self,
        missing_fields: List[str],
        current_category: Optional[str] = None,
        language: str = "English"
    ) -> FollowUpResponse:
        """Generates minimal, high-value follow-up questions without external LLM calls."""
        lang_lower = (language or "English").lower()
        fields = [f.strip().lower() for f in (missing_fields or []) if f and f.strip()]
        if not fields:
            fields = ["landmark"]

        questions: List[FollowUpQuestion] = []
        for field in fields[:2]:
            if "landmark" in field or "location" in field:
                if "kannada" in lang_lower:
                    questions.append(FollowUpQuestion(
                        field_name="landmark",
                        question="ಸಮಸ್ಯೆ ಇರುವ ಸ್ಥಳದ ಹತ್ತಿರದ ಪ್ರಮುಖ ಗುರುತು (ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್) ಯಾವುದು?",
                        hint="ಉದಾ: ABC ಶಾಲೆಯ ಹತ್ತಿರ, ನೀರಿನ ಟ್ಯಾಂಕ್ ಎದುರು",
                        options=None
                    ))
                elif "hindi" in lang_lower:
                    questions.append(FollowUpQuestion(
                        field_name="landmark",
                        question="समस्या वाले स्थान के पास का प्रमुख लैंडमार्क क्या है?",
                        hint="उदा: ABC स्कूल के पास, पानी की टंकी के सामने",
                        options=None
                    ))
                else:
                    questions.append(FollowUpQuestion(
                        field_name="landmark",
                        question="What is the nearest prominent landmark (school, shop, temple, or junction)?",
                        hint="e.g. Near ABC School main gate, opposite water tank",
                        options=None
                    ))
            elif "duration" in field or "time" in field:
                questions.append(FollowUpQuestion(
                    field_name="duration",
                    question=(
                        "ಈ ಸಮಸ್ಯೆ ಎಷ್ಟು ದಿನಗಳಿಂದ ಇದೆ?" if "kannada" in lang_lower else
                        "यह समस्या कितने समय से बनी हुई है?" if "hindi" in lang_lower else
                        "How long has this civic issue persisted?"
                    ),
                    hint=None,
                    options=["Less than a month", "1 to 6 months", "More than 6 months", "Not sure"]
                ))
            elif "safety" in field or "accident" in field or "injur" in field:
                questions.append(FollowUpQuestion(
                    field_name="accident_reported",
                    question=(
                        "ಈ ಸಮಸ್ಯೆಯಿಂದ ಯಾವುದೇ ಅಪಘಾತ ಅಥವಾ ಗಾಯಗಳು ಸಂಭವಿಸಿವೆಯೇ?" if "kannada" in lang_lower else
                        "क्या इस समस्या के कारण कोई दुर्घटना या चोट हुई है?" if "hindi" in lang_lower else
                        "Have any accidents, skids, or injuries occurred because of this hazard?"
                    ),
                    hint=None,
                    options=["Yes", "No", "Not sure"]
                ))
            else:
                questions.append(FollowUpQuestion(
                    field_name=field,
                    question=f"Please share brief details about {field.replace('_', ' ')} for this {current_category or 'civic'} issue.",
                    hint=None,
                    options=None
                ))

        return FollowUpResponse(questions=questions)

    def generate_follow_up(
        self,
        missing_fields: List[str],
        current_category: Optional[str] = None,
        original_text: str = "",
        language: str = "English"
    ) -> FollowUpResponse:
        """Generates 1-2 targeted follow-up questions for missing critical complaint details."""
        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_follow_up(missing_fields, current_category, language)

        client = self.groq_client
        system_prompt = get_prompt("followup_generation")
        user_content = (
            f"Original Complaint: \"{original_text}\"\n"
            f"Current Category: {current_category or 'General Civic Issue'}\n"
            f"Missing Fields: {json.dumps(missing_fields or ['landmark'])}\n"
            f"Requested Language: {language}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            raw_questions = data.get("questions") or []
            parsed_questions = [
                FollowUpQuestion(
                    field_name=q.get("field_name") or "details",
                    question=q.get("question") or "Could you provide more location details?",
                    hint=q.get("hint"),
                    options=q.get("options")
                )
                for q in raw_questions[:2]
                if isinstance(q, dict) and q.get("question")
            ]
            if not parsed_questions:
                return self._heuristic_follow_up(missing_fields, current_category, language)
            return FollowUpResponse(questions=parsed_questions)
        except Exception as e:
            logger.error(f"Follow-up generation error: {e}")
            return self._heuristic_follow_up(missing_fields, current_category, language)

    def simplify_official_response(self, req: ResponseSimplificationRequest) -> ResponseSimplificationResponse:
        """
        Translates bureaucratic or technical municipal notices into citizen-friendly summaries.
        """
        text = req.official_response or ""
        lang = req.language or "English"

        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_simplify_response(text, req.issue_title, lang)

        client = self.groq_client
        system_prompt = get_prompt("response_simplification")
        user_content = (
            f"Official Response: \"{text}\"\n"
            f"Issue Title: {req.issue_title or 'Civic Problem'}\n"
            f"Target Language: {lang}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            return ResponseSimplificationResponse(
                simplified_summary=data.get("simplified_summary") or data.get("simplified_text") or text,
                key_action_points=data.get("key_action_points") or data.get("key_actions") or ["Review completed", "Follow-up scheduled"],
                estimated_timeframe=data.get("estimated_timeframe") or data.get("estimated_timeline"),
                current_status_meaning=data.get("current_status_meaning") or "Work order registered by the municipal division.",
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Response simplification error: {e}")
            return self._heuristic_simplify_response(text, req.issue_title, lang)

    def simplify_response(self, official_text: str, issue_title: Optional[str] = None, language: str = "English") -> ResponseSimplificationResponse:
        return self.simplify_official_response(ResponseSimplificationRequest(
            official_response=official_text,
            issue_title=issue_title,
            language=language
        ))

    def consolidate_issue_summary(self, req: CivicConsolidationRequest) -> CivicConsolidationResponse:
        """
        Synthesizes multiple individual citizen complaints into a grounded, cohesive narrative summary.
        """
        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_consolidate(req)

        client = self.groq_client
        system_prompt = get_prompt("issue_summary")
        complaints_list = "\n".join([f"- Report #{i+1}: \"{t}\"" for i, t in enumerate(req.complaint_texts)])
        user_content = (
            f"Civic Issue Title: {req.issue_title}\n"
            f"Category: {req.category}\n"
            f"Area: {req.area}\n"
            f"Verified Facts:\n"
            f"- Citizen supporters: {req.supporters_count}\n"
            f"- Citizen-reported accidents: {req.accidents_count}\n"
            f"- Reported injuries: {req.injuries_count}\n"
            f"Individual Citizen Complaints:\n{complaints_list}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            return CivicConsolidationResponse(
                consolidated_title=data.get("consolidated_title") or req.issue_title,
                executive_summary=data.get("executive_summary") or f"Multiple citizens have reported {req.issue_title.lower()} in {req.area}.",
                key_symptoms=data.get("key_symptoms") or [req.category, f"{len(req.complaint_texts)} citizen reports"],
                safety_risk_summary=data.get("safety_risk_summary"),
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Consolidation summary error: {e}")
            return self._heuristic_consolidate(req)

    def _heuristic_consolidate(self, req: CivicConsolidationRequest) -> CivicConsolidationResponse:
        num_reports = len(req.complaint_texts)
        acc_text = f" with {req.accidents_count} reported accident(s)" if req.accidents_count > 0 else ""
        summary = (
            f"Residents have submitted {num_reports} report(s) regarding {req.issue_title.lower()} "
            f"in {req.area}{acc_text}. The issue has gathered backing from {req.supporters_count} neighborhood supporters."
        )
        return CivicConsolidationResponse(
            consolidated_title=req.issue_title,
            executive_summary=summary,
            key_symptoms=[req.category, f"{num_reports} citizen complaints", f"{req.supporters_count} supporters"],
            safety_risk_summary=f"{req.accidents_count} citizen accident(s) logged" if req.accidents_count > 0 else None,
            is_fallback=True
        )

    def _heuristic_image_observation(self, req: ImageObservationRequest) -> ImageObservationResponse:
        """Fallback observation metadata when Groq is unavailable."""
        cat = req.category or "Civic Infrastructure"
        return ImageObservationResponse(
            observed_category=cat,
            visual_features=["Infrastructure surface visible", "Site condition logged"],
            apparent_severity_rating=3,
            image_clarity="clear",
            disclaimer="AI-assisted visual observation. AI cannot verify complaint authenticity.",
            is_fallback=True
        )

    def analyze_image_observation(self, req: ImageObservationRequest) -> ImageObservationResponse:
        """
        AI-assisted visual observation of evidence metadata (with strict disclaimer).
        """
        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_image_observation(req)

        client = self.groq_client
        system_prompt = get_prompt("image_observation")
        user_content = (
            f"Evidence Image Reference: {req.image_url or 'Uploaded photo'}\n"
            f"Reported Category: {req.category or 'Civic Infrastructure'}\n"
            f"Citizen Description: \"{req.complaint_text or 'No accompanying text provided.'}\"\n"
            f"Note: Base observations strictly on the supplied context without claiming authenticity verification.\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            raw_severity = int(data.get("apparent_severity_rating", 3))
            severity = max(1, min(5, raw_severity))
            clarity = data.get("image_clarity") or "clear"
            if clarity not in ("clear", "moderate", "blurry", "low_light"):
                clarity = "clear"
            features = data.get("visual_features") or ["Infrastructure condition noted"]

            return ImageObservationResponse(
                observed_category=data.get("observed_category") or req.category or "Civic Infrastructure",
                visual_features=[str(f) for f in features[:5]],
                apparent_severity_rating=severity,
                image_clarity=clarity,
                disclaimer="AI-assisted visual observation. AI cannot verify complaint authenticity.",
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Image observation error: {e}")
            return self._heuristic_image_observation(req)

    @staticmethod
    def _heuristic_translate(text: str, target_language: str) -> str:
        """Offline/fallback civic term translator into Kannada or Hindi when Groq is unavailable."""
        t_low = (target_language or "English").lower()
        if not text or ("kannada" not in t_low and "hindi" not in t_low):
            return text

        replacements = (
            [
                (r"\bRoads & Footpaths\b", "ರಸ್ತೆಗಳು ಮತ್ತು ಪಾದಚಾರಿ ಮಾರ್ಗಗಳು"),
                (r"\bWater & Sewage\b", "ನೀರು ಮತ್ತು ಒಳಚರಂಡಿ"),
                (r"\bStreet Lighting\b", "ಬೀದಿದೀಪಗಳು"),
                (r"\bGarbage & Sanitation\b", "ಕಸ ಮತ್ತು ನೈರ್ಮಲ್ಯ"),
                (r"\bPublic Safety & Hazards\b", "ಸಾರ್ವಜನಿಕ ಸುರಕ್ಷತೆ ಮತ್ತು ಅಪಾಯಗಳು"),
                (r"\bParks & Environment\b", "ಉದ್ಯಾನವನಗಳು ಮತ್ತು ಪರಿಸರ"),
                (r"\bGokulam\b", "ಗೋಕುಲಂ"),
                (r"\bKuvempunagar\b", "ಕುವೆಂಪುನಗರ"),
                (r"\bVijayanagar\b", "ವಿಜಯನಗರ"),
                (r"\bHebbal\b", "ಹೆಬ್ಬಾಳ್"),
                (r"\bSaraswathipuram\b", "ಸರಸ್ವತಿಪುರಂ"),
                (r"\bJayalakshmipuram\b", "ಜಯಲಕ್ಷ್ಮೀಪುರಂ"),
                (r"\bMysuru\b|\bMysore\b", "ಮೈಸೂರು"),
                (r"\bpotholes?\b", "ರಸ್ತೆ ಗುಂಡಿ"),
                (r"\bcraters?\b", "ದೊಡ್ಡ ಗುಂಡಿ"),
                (r"\bwater\b", "ನೀರು"),
                (r"\bsewage\b", "ಒಳಚರಂಡಿ"),
                (r"\bdrainage\b|\bdrinage\b|\bdrain\b", "ಚರಂಡಿ"),
                (r"\bgarbage\b|\btrash\b|\bwaste\b", "ಕಸ"),
                (r"\bstreetlights?\b|\blight\b", "ಬೀದಿದೀಪ"),
                (r"\bpower cable\b|\bcable\b|\bwire\b", "ವಿದ್ಯುತ್ ತಂತಿ"),
                (r"\broad\b|\bstreet\b", "ರಸ್ತೆ"),
                (r"\bfootpath\b", "ಪಾದಚಾರಿ ಮಾರ್ಗ"),
                (r"\boverflowing\b", "ತುಂಬಿ ಹರಿಯುತ್ತಿರುವ"),
                (r"\bblocked\b", "ಕಟ್ಟಿಕೊಂಡಿದೆ"),
                (r"\bdamaged\b|\bbroken\b", "ಹಾನಿಗೊಳಗಾಗಿದೆ"),
                (r"\bdangerous\b|\bhazard\b", "ಅಪಾಯಕಾರಿ"),
                (r"\bnear\b", "ಹತ್ತಿರ"),
                (r"\bin\b", "ನಲ್ಲಿ"),
                (r"\breported\b", "ವರದಿಯಾಗಿದೆ"),
                (r"\bin_progress\b|\bin progress\b", "ಪ್ರಗತಿಯಲ್ಲಿದೆ"),
                (r"\bcompleted\b|\bresolved\b", "ಪರಿಹರಿಸಲಾಗಿದೆ"),
                (r"\bassigned\b", "ನಿಯೋಜಿಸಲಾಗಿದೆ"),
            ]
            if "kannada" in t_low
            else [
                (r"\bRoads & Footpaths\b", "सड़कें और फुटपाथ"),
                (r"\bWater & Sewage\b", "जल और सीवेज"),
                (r"\bStreet Lighting\b", "स्ट्रीट लाइटिंग"),
                (r"\bGarbage & Sanitation\b", "कचरा और स्वच्छता"),
                (r"\bPublic Safety & Hazards\b", "सार्वजनिक सुरक्षा और खतरे"),
                (r"\bParks & Environment\b", "पार्क और पर्यावरण"),
                (r"\bGokulam\b", "गोकुलम"),
                (r"\bKuvempunagar\b", "कुवेम्पुनगर"),
                (r"\bVijayanagar\b", "विजयनगर"),
                (r"\bHebbal\b", "हेब्बाल"),
                (r"\bSaraswathipuram\b", "सरस्वतीपुरम"),
                (r"\bJayalakshmipuram\b", "जयलक्ष्मीपुरम"),
                (r"\bMysuru\b|\bMysore\b", "मैसूर"),
                (r"\bpotholes?\b", "गड्ढा"),
                (r"\bcraters?\b", "बड़ा गड्ढा"),
                (r"\bwater\b", "पानी"),
                (r"\bsewage\b", "सीवेज"),
                (r"\bdrainage\b|\bdrinage\b|\bdrain\b", "नाली"),
                (r"\bgarbage\b|\btrash\b|\bwaste\b", "कचरा"),
                (r"\bstreetlights?\b|\blight\b", "स्ट्रीटलाइट"),
                (r"\bpower cable\b|\bcable\b|\bwire\b", "बिजली का तार"),
                (r"\broad\b|\bstreet\b", "सड़क"),
                (r"\bfootpath\b", "फुटपाथ"),
                (r"\boverflowing\b", "उफनता हुआ"),
                (r"\bblocked\b", "बंद"),
                (r"\bdamaged\b|\bbroken\b", "क्षतिग्रस्त"),
                (r"\bdangerous\b|\bhazard\b", "खतरनाक"),
                (r"\bnear\b", "के पास"),
                (r"\bin\b", "में"),
                (r"\breported\b", "दर्ज"),
                (r"\bin_progress\b|\bin progress\b", "प्रगति पर"),
                (r"\bcompleted\b|\bresolved\b", "हल किया गया"),
                (r"\bassigned\b", "नियुक्त"),
            ]
        )

        out = text
        for pattern, replacement in replacements:
            out = re.sub(pattern, replacement, out, flags=re.IGNORECASE)
        return out

    def translate_dynamic_content(self, req: TranslationRequest) -> TranslationResponse:
        """
        Translates dynamic AI explanations into English, Kannada, or Hindi.
        """
        if req.target_language.lower() in ("english", "en") and not req.source_language:
            return TranslationResponse(
                translated_text=req.text,
                source_language="English",
                target_language="English",
                is_fallback=False
            )

        if not settings.is_groq_configured or not self.groq_client:
            return TranslationResponse(
                translated_text=self._heuristic_translate(req.text, req.target_language),
                source_language=req.source_language or "English",
                target_language=req.target_language,
                is_fallback=True
            )

        client = self.groq_client
        system_prompt = get_prompt("multilingual_translation")
        user_content = (
            f"Text to translate: \"{req.text}\"\n"
            f"Target Language: {req.target_language}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            return TranslationResponse(
                translated_text=data.get("translated_text") or req.text,
                source_language=data.get("source_language") or "English",
                target_language=req.target_language,
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Translation error: {e}")
            return TranslationResponse(
                translated_text=self._heuristic_translate(req.text, req.target_language),
                source_language="English",
                target_language=req.target_language,
                is_fallback=True
            )

    def _heuristic_explain_priority(
        self,
        issue_id: str,
        title: str,
        category: str,
        priority_level: str,
        priority_score: int,
        accidents_count: int = 0,
        injuries_count: int = 0,
        support_count: int = 0,
        complaints_count: int = 1,
        duration: str = "not_sure",
        evidence_count: int = 0,
        language: str = "English"
    ) -> Dict[str, Any]:
        """Fact-constrained explanation generated from exact numbers without hallucinations."""
        key_factors = []
        if accidents_count > 0:
            key_factors.append(f"{accidents_count} citizen-reported accident(s)")
        if injuries_count > 0:
            key_factors.append(f"{injuries_count} injury report(s)")
        if support_count > 0:
            key_factors.append(f"{support_count} neighborhood residents")
        if complaints_count > 1:
            key_factors.append(f"{complaints_count} independent reports")
        if evidence_count > 0:
            key_factors.append(f"{evidence_count} attached photo(s)")

        explanation_text = (
            f"This {category} issue has been evaluated with a priority score of {priority_score}/100 "
            f"({priority_level}) based on {accidents_count} citizen-reported accident(s), "
            f"{injuries_count} injury report(s), backing from {support_count} neighborhood residents, "
            f"and {complaints_count} consolidated complaint reports."
        )

        return {
            "issue_id": issue_id,
            "priority_level": priority_level,
            "priority_score": priority_score,
            "explanation": explanation_text,
            "key_factors_summary": key_factors,
            "is_fallback": True
        }

    def explain_issue_priority(
        self,
        issue_id: str,
        title: str,
        category: str,
        priority_level: str,
        priority_score: int,
        accidents_count: int = 0,
        injuries_count: int = 0,
        support_count: int = 0,
        complaints_count: int = 1,
        duration: str = "not_sure",
        evidence_count: int = 0,
        language: str = "English"
    ) -> Dict[str, Any]:
        if not settings.is_groq_configured or not self.groq_client:
            return self._heuristic_explain_priority(
                issue_id=issue_id,
                title=title,
                category=category,
                priority_level=priority_level,
                priority_score=priority_score,
                accidents_count=accidents_count,
                injuries_count=injuries_count,
                support_count=support_count,
                complaints_count=complaints_count,
                duration=duration,
                evidence_count=evidence_count,
                language=language
            )

        client = self.groq_client
        system_prompt = get_prompt("priority_explanation")
        user_content = (
            f"Issue Title: {title}\n"
            f"Category: {category}\n"
            f"Target Language: {language}\n"
            f"Deterministic Priority Level: {priority_level}\n"
            f"Deterministic Priority Score: {priority_score}/100\n"
            f"Verified Facts:\n"
            f"- Citizen-reported accidents: {accidents_count}\n"
            f"- Citizen-reported injuries: {injuries_count}\n"
            f"- Verified community supporters: {support_count}\n"
            f"- Consolidated independent complaints: {complaints_count}\n"
            f"- Estimated duration: {duration}\n"
            f"- Photo evidence count: {evidence_count}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            return {
                "issue_id": issue_id,
                "priority_level": priority_level,
                "priority_score": priority_score,
                "explanation": data.get("explanation") or f"This issue is scored {priority_score}/100 based on verified community safety factors.",
                "key_factors_summary": data.get("key_factors_summary") or [f"Score: {priority_score}", f"{accidents_count} accidents"],
                "is_fallback": False
            }
        except Exception as e:
            logger.error(f"Priority explanation error: {e}")
            return self._heuristic_explain_priority(
                issue_id=issue_id,
                title=title,
                category=category,
                priority_level=priority_level,
                priority_score=priority_score,
                accidents_count=accidents_count,
                injuries_count=injuries_count,
                support_count=support_count,
                complaints_count=complaints_count,
                duration=duration,
                evidence_count=evidence_count,
                language=language
            )

    explain_priority = explain_issue_priority

    def assist_citizen_query(
        self,
        query: str,
        context: Optional[str] = None,
        language: str = "English",
        role: str = "citizen",
        area: Optional[str] = None,
        department: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Real-time multi-role, multi-lingual assistant for Citizens, Corporation Officials, and Field Workers.
        Queries live database state to provide grounded, real-time answers in English, Kannada, or Hindi.
        """
        # Fetch Real-Time Live Database State
        live_data = self._gather_live_context(role=role, area=area, department=department, user_id=user_id)

        if not settings.is_groq_configured or not self.groq_client:
            return self._realtime_heuristic_assist(
                query=query,
                role=role,
                language=language,
                area=area,
                department=department,
                live_data=live_data
            )

        client = self.groq_client
        system_prompt = get_prompt("civic_assistant")
        
        # Build Real-Time Context string
        live_context_str = (
            f"=== LIVE REAL-TIME DATABASE CONTEXT (MYSURU MCC) ===\n"
            f"User Role: {role.upper()}\n"
            f"User Mysore Locality: {area or 'Mysore City'}\n"
            f"User Department: {department or 'General'}\n"
            f"Total Live Civic Issues in System: {live_data.get('total_issues', 0)}\n"
            f"Active Issues in {area or 'User Ward'}: {live_data.get('area_issues_count', 0)}\n"
            f"Critical / High Priority Backlog: {live_data.get('critical_count', 0)}\n"
            f"Recent Area Issues: {json.dumps(live_data.get('area_issue_titles', []), ensure_ascii=False)}\n"
        )
        if role == "worker" and live_data.get("worker_tasks"):
            live_context_str += f"Worker Live Tasks: {json.dumps(live_data.get('worker_tasks', []), ensure_ascii=False)}\n"
        if role == "corporation":
            live_context_str += f"Corporation Triage Backlog: {live_data.get('triage_count', 0)} items\n"

        user_content = (
            f"User Question: \"{query}\"\n"
            f"Active Role: {role}\n"
            f"Requested Language: {language}\n"
            f"Real-Time Database Snapshot:\n{live_context_str}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.2,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            return {
                "answer": data.get("answer") or "CivicConnect AI is actively tracking live Mysuru municipal operations.",
                "suggested_actions": data.get("suggested_actions") or (
                    ["Report Problem", "Explore Ward Issues"] if role == "citizen" else
                    ["View Triage Queue", "Assign Crew"] if role == "corporation" else
                    ["View Task Queue", "Upload Inspection Photo"]
                ),
                "helpful_links": data.get("helpful_links") or (
                    ["/citizen/report", "/citizen/issues"] if role == "citizen" else
                    ["/corporation", "/corporation/issues"] if role == "corporation" else
                    ["/worker", "/worker/tasks"]
                ),
                "is_fallback": False,
                "language": language
            }
        except Exception as e:
            logger.error(f"Civic assistant Groq error: {e}")
            return self._realtime_heuristic_assist(
                query=query,
                role=role,
                language=language,
                area=area,
                department=department,
                live_data=live_data
            )

    def _gather_live_context(
        self,
        role: str,
        area: Optional[str],
        department: Optional[str],
        user_id: Optional[str]
    ) -> Dict[str, Any]:
        """Queries live Supabase/memory tables in real time to assemble factual context."""
        try:
            from app.services.supabase_service import supabase_service
            all_issues = supabase_service.list_civic_issues(status="all", limit=50)
            
            user_area = (area or "Gokulam").strip().lower()
            area_issues = [
                i for i in all_issues
                if i.area and (user_area in i.area.lower() or i.area.lower() in user_area)
            ]
            titles_source = area_issues if area_issues else all_issues
            
            critical_count = sum(
                1 for i in all_issues
                if getattr(i, "priority_level", None) and (
                    i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level)
                ).lower() in ("critical", "high")
            )
            
            worker_tasks_summary = []
            if role == "worker" and user_id:
                try:
                    tasks = supabase_service.list_worker_tasks(worker_id=user_id)
                    for t in tasks[:5]:
                        worker_tasks_summary.append({
                            "title": t.title,
                            "area": t.area,
                            "landmark": t.landmark,
                            "status": t.status.value if hasattr(t.status, "value") else str(t.status),
                            "priority": t.priority_level.value if hasattr(t.priority_level, "value") else str(t.priority_level)
                        })
                except Exception:
                    pass

            triage_count = len(all_issues)
            if role == "corporation":
                try:
                    c_stats = supabase_service.get_corporation_dashboard_stats(department=department, area=area)
                    triage_count = c_stats.total_active_issues
                except Exception:
                    pass

            return {
                "total_issues": len(all_issues),
                "area_issues_count": len(area_issues),
                "critical_count": critical_count,
                "area_issue_titles": [{"title": i.title, "status": i.status.value if hasattr(i.status, "value") else str(i.status), "score": i.priority_score} for i in titles_source[:4]],
                "worker_tasks": worker_tasks_summary,
                "triage_count": triage_count,
                "active_area": area or "Gokulam"
            }
        except Exception as e:
            logger.warning(f"Error gathering live context: {e}")
            return {
                "total_issues": 3,
                "area_issues_count": 1,
                "critical_count": 1,
                "area_issue_titles": [{"title": "Contour Road Pothole", "status": "in_progress", "score": 88}],
                "worker_tasks": [],
                "triage_count": 3,
                "active_area": area or "Gokulam"
            }

    def _realtime_heuristic_assist(
        self,
        query: str,
        role: str,
        language: str,
        area: Optional[str],
        department: Optional[str],
        live_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Dynamically generates real-time, data-grounded responses in English, Kannada, and Hindi
        reflecting live database state.
        """
        q = query.lower()
        active_area = area or live_data.get("active_area", "Gokulam")
        total_iss = live_data.get("total_issues", 0)
        area_iss = live_data.get("area_issues_count", 0)
        crit_iss = live_data.get("critical_count", 0)
        recent_titles = live_data.get("area_issue_titles", [])
        worker_tasks = live_data.get("worker_tasks", [])

        # Format area issues summary string
        if recent_titles:
            recent_titles_en = ", ".join([f"'{t['title']}' (Status: {t['status']})" for t in recent_titles])
            recent_titles_kn = ", ".join([f"'{t['title']}' (ಸ್ಥಿತಿ: {t['status']})" for t in recent_titles])
            recent_titles_hi = ", ".join([f"'{t['title']}' (स्थिति: {t['status']})" for t in recent_titles])
        else:
            recent_titles_en = f"No open issues currently reported in {active_area}."
            recent_titles_kn = f"{active_area} ನಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಬಾಕಿ ಸಮಸ್ಯೆಗಳಿಲ್ಲ."
            recent_titles_hi = f"{active_area} में वर्तमान में कोई लंबित समस्या नहीं है।"

        # -------------------------------------------------------------
        # 1. FIELD WORKER ROLE
        # -------------------------------------------------------------
        if role == "worker":
            if "task" in q or "work" in q or "ಕಾರ್ಯ" in q or "ಕೆಲಸ" in q or "काम" in q or "कार्य" in q:
                if worker_tasks:
                    task_str_en = f"You have {len(worker_tasks)} active assigned tasks in Mysuru: " + "; ".join([f"{t['title']} at {t['area']} ({t['status']})" for t in worker_tasks])
                    task_str_kn = f"ನಿಮಗೆ ಮೈಸೂರಿನಲ್ಲಿ {len(worker_tasks)} ನಿಯೋಜಿತ ಕಾರ್ಯಗಳಿವೆ: " + "; ".join([f"{t['title']} - {t['area']} (ಸ್ಥಿತಿ: {t['status']})" for t in worker_tasks])
                    task_str_hi = f"आपके पास मैसूर में {len(worker_tasks)} सक्रिय कार्य हैं: " + "; ".join([f"{t['title']} - {t['area']} (स्थिति: {t['status']})" for t in worker_tasks])
                else:
                    task_str_en = f"You currently have no pending tasks in your queue. Across Mysuru, there are {total_iss} active civic reports."
                    task_str_kn = f"ನಿಮ್ಮ ಸರದಿಯಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಬಾಕಿ ಕೆಲಸಗಳಿಲ್ಲ. ಮೈಸೂರು ನಗರದಲ್ಲಿ ಒಟ್ಟು {total_iss} ಸಾರ್ವಜನಿಕ ವರದಿಗಳಿವೆ."
                    task_str_hi = f"आपकी सूची में वर्तमान में कोई लंबित कार्य नहीं है। मैसूर भर में {total_iss} सक्रिय नागरिक रिपोर्ट हैं।"

                if language == "Kannada":
                    ans = task_str_kn + "\n\nಸ್ಥಳ ಪರಿಶೀಲನೆ ಆರಂಭಿಸಲು 'Start Inspection' ಕ್ಲಿಕ್ ಮಾಡಿ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."
                    actions = ["ನನ್ನ ಕೆಲಸಗಳ ಪಟ್ಟಿ", "ಪರಿಶೀಲನೆ ಫೋಟೋ ಅಪ್‌ಲೋಡ್"]
                elif language == "Hindi":
                    ans = task_str_hi + "\n\nकार्य शुरू करने के लिए 'Start Inspection' पर क्लिक करके फोटो अपलोड करें।"
                    actions = ["मेरी कार्य सूची", "निरीक्षण फोटो अपलोड"]
                else:
                    ans = task_str_en + "\n\nClick 'Start Inspection' to record initial site condition and upload inspection photos."
                    actions = ["View Task Queue", "Upload Inspection Photo"]

                return {
                    "answer": ans,
                    "suggested_actions": actions,
                    "helpful_links": ["/worker", "/worker/tasks"],
                    "is_fallback": True,
                    "language": language
                }

            elif "photo" in q or "inspection" in q or "ಫೋಟೋ" in q or "ತಪಾಸಣೆ" in q or "फोटो" in q:
                if language == "Kannada":
                    ans = "ಫೀಲ್ಡ್ ವರ್ಕರ್ ಪ್ರಕ್ರಿಯೆ: 1) ಸ್ಥಳಕ್ಕೆ ತಲುಪಿ 'Start Inspection' ಮೂಲಕ ಆರಂಭಿಕ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ. 2) ಕಾಮಗಾರಿ ಮುಗಿದ ಮೇಲೆ 'Complete Task' ನಲ್ಲಿ ಪೂರ್ಣಗೊಂಡ ಫೋಟೋ ಮತ್ತು ಟಿಪ್ಪಣಿ ಸಲ್ಲಿಸಿ."
                    actions = ["ಕಾರ್ಯಗಳ ಪಟ್ಟಿ", "ಸ್ಥಿತಿ ಬದಲಾಯಿಸಿ"]
                elif language == "Hindi":
                    ans = "फील्ड वर्कर प्रक्रिया: 1) कार्यस्थल पर पहुंचकर 'Start Inspection' के साथ प्रारंभिक फोटो अपलोड करें। 2) कार्य पूरा होने पर 'Complete Task' में अंतिम फोटो और रिपोर्ट दर्ज करें।"
                    actions = ["कार्य सूची", "स्थिति अपडेट करें"]
                else:
                    ans = "Field Operations Protocol: 1) Upon arrival, click 'Start Inspection' and upload before-repair photos. 2) Once repairs conclude, submit completion notes with after-repair evidence under 'Complete Task'."
                    actions = ["Open Task Queue", "Submit Progress"]

                return {
                    "answer": ans,
                    "suggested_actions": actions,
                    "helpful_links": ["/worker"],
                    "is_fallback": True,
                    "language": language
                }

        # -------------------------------------------------------------
        # 2. CORPORATION OFFICIAL ROLE
        # -------------------------------------------------------------
        if role == "corporation":
            if "triage" in q or "priority" in q or "backlog" in q or "ಆದ್ಯತೆ" in q or "ಬಾಕಿ" in q or "प्राथमिकता" in q:
                if language == "Kannada":
                    ans = f"ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆ (MCC) ಲೈವ್ ಸ್ಥಿತಿ: ಒಟ್ಟು {total_iss} ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳಿವೆ. ಇದರಲ್ಲಿ {crit_iss} ಅಧಿಕ/ತುರ್ತು ಆದ್ಯತೆಯ ವರದಿಗಳಾಗಿವೆ. {active_area} ವಾರ್ಡ್‌ನಲ್ಲಿ {area_iss} ಸಕ್ರಿಯ ವರದಿಗಳಿವೆ: {recent_titles_kn}."
                    actions = ["ಆದ್ಯತಾ ಪರಿಶೀಲನೆ", "ಕೆಲಸಗಾರರ ನಿಯೋಜನೆ", "ಅಧಿಕೃತ ಪ್ರಕಟಣೆ"]
                elif language == "Hindi":
                    ans = f"मैसूर नगर निगम (MCC) लाइव स्थिति: कुल {total_iss} नागरिक समस्याएं दर्ज हैं, जिनमें {crit_iss} उच्च/महत्वपूर्ण प्राथमिकता वाली हैं। {active_area} वार्ड में {area_iss} सक्रिय मामले हैं: {recent_titles_hi}."
                    actions = ["प्राथमिकता समीक्षा", "कार्यकर्ता आवंटन", "आधिकारिक सूचना"]
                else:
                    ans = f"MCC Live Operations Summary: There are currently {total_iss} active civic issues across Mysuru ({crit_iss} Critical/High Urgency). In {active_area} ward, there are {area_iss} issues: {recent_titles_en}."
                    actions = ["Open Priority Triage", "Assign Field Crews", "Post Official Notice"]

                return {
                    "answer": ans,
                    "suggested_actions": actions,
                    "helpful_links": ["/corporation", "/corporation/issues"],
                    "is_fallback": True,
                    "language": language
                }

        # -------------------------------------------------------------
        # 3. CITIZEN ROLE & GENERAL QUERIES
        # -------------------------------------------------------------
        if "near" in q or "area" in q or "ward" in q or "gokulam" in q or "kuvempunagar" in q or "vijayanagar" in q or "ಪ್ರದೇಶ" in q or "ಸಮಸ್ಯೆ" in q or "क्षेत्र" in q:
            if language == "Kannada":
                ans = f"{active_area} ಮೈಸೂರು ಲೈವ್ ಮಾಹಿತಿ: ನಿಮ್ಮ ಪ್ರದೇಶದಲ್ಲಿ {area_iss} ಸಕ್ರಿಯ ನಾಗರಿಕ ಸಮಸ್ಯೆಗಳಿವೆ ({recent_titles_kn}). ಮೈಸೂರು ನಗರದಲ್ಲಿ ಒಟ್ಟು {total_iss} ಸಮಸ್ಯೆಗಳು ದಾಖಲಾಗಿವೆ. ಹೊಸ ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಲು ಅಥವಾ ಅಸ್ತಿತ್ವದಲ್ಲಿರುವ ಸಮಸ್ಯೆಗೆ ಬೆಂಬಲ ನೀಡಲು ಕೆಳಗಿನ ಲಿಂಕ್ ಬಳಸಿ."
                actions = ["ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಿ", "ಸ್ಥಳೀಯ ಸಮಸ್ಯೆಗಳು", "ಪ್ರಗತಿ ಪರಿಶೀಲನೆ"]
            elif language == "Hindi":
                ans = f"{active_area} मैसूर लाइव अपडेट: आपके क्षेत्र में {area_iss} सक्रिय समस्याएं हैं ({recent_titles_hi})। पूरे मैसूर में कुल {total_iss} मामले दर्ज हैं। नई समस्या दर्ज करने या समर्थन देने के लिए नीचे दिए गए विकल्प चुनें।"
                actions = ["समस्या रिपोर्ट करें", "स्थानीय समस्याएं", "प्रगति देखें"]
            else:
                ans = f"Live Update for {active_area}, Mysuru: There are currently {area_iss} active civic reports in your area ({recent_titles_en}). City-wide, {total_iss} issues are under management by MCC."
                actions = ["Report a Problem", "Explore Ward Issues", "Track Progress"]

            return {
                "answer": ans,
                "suggested_actions": actions,
                "helpful_links": ["/citizen/report", "/citizen/issues"],
                "is_fallback": True,
                "language": language
            }

        elif "report" in q or "submit" in q or "ಹೇಗೆ" in q or "ದಾಖಲಿಸು" in q or "रिपोर्ट" in q:
            if language == "Kannada":
                ans = "ಸಮಸ್ಯೆ ವರದಿ ಮಾಡುವ ವಿಧಾನ: 1) 'Report a Problem' ಕ್ಲಿಕ್ ಮಾಡಿ. 2) ನಿಮ್ಮ ಪ್ರದೇಶ (ಉದಾ: ಗೋಕುಲಂ, ವಿಜಯನಗರ), ರಸ್ತೆ ಹೆಸರು ಹಾಗೂ ಸಮಸ್ಯೆಯನ್ನು ನಿಮ್ಮ ಭಾಷೆಯಲ್ಲಿ ವಿವರಿಸಿ. 3) ನಮ್ಮ AI ಸಿಸ್ಟಮ್ ನಕಲಿ ವರದಿ ತಡೆಗಟ್ಟಿ, ತುರ್ತು ಆದ್ಯತೆ ಲೆಕ್ಕಹಾಕಿ ಪಾಲಿಕೆಗೆ ಕಳುಹಿಸುತ್ತದೆ."
                actions = ["ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಿ", "ವಾರ್ಡ್ ಸಮಸ್ಯೆಗಳು"]
            elif language == "Hindi":
                ans = "समस्या दर्ज करने की प्रक्रिया: 1) 'Report a Problem' पर क्लिक करें। 2) अपने मैसूर क्षेत्र (उदा: गोकुलम, विजयनगर) और समस्या का विवरण लिखें। 3) हमारा AI सिस्टम डुप्लिकेट की जांच करेगा और प्राथमिकता तय करके निगम को भेजेगा।"
                actions = ["समस्या रिपोर्ट करें", "वार्ड समस्याएं"]
            else:
                ans = "How to Report a Problem: 1) Click 'Report a Problem'. 2) Select your Mysuru locality (e.g. Gokulam, Kuvempunagar) and describe the problem in your words. 3) Our AI analyzes safety hazards, calculates priority, and prevents duplicate records."
                actions = ["Report a Problem", "Explore Issues"]

            return {
                "answer": ans,
                "suggested_actions": actions,
                "helpful_links": ["/citizen/report", "/citizen/issues"],
                "is_fallback": True,
                "language": language
            }

        elif "support" in q or "upvote" in q or "ಬೆಂಬಲ" in q or "ಸಮರ್ಥನ" in q:
            if language == "Kannada":
                ans = "ಬೆಂಬಲ (Support) ನೀಡುವುದು ಎಂದರೆ: ನಿಮ್ಮ ಬಡಾವಣೆಯಲ್ಲಿ ಈಗಾಗಲೇ ದಾಖಲಾಗಿರುವ ಸಮಸ್ಯೆಗೆ ನಿಮ್ಮ ಮತ ನೀಡುವುದು. ಇದು ಹೊಸ ನಕಲಿ ಟಿಕೆಟ್ ಸೃಷ್ಟಿಸದೆ, ಸಮಸ್ಯೆಯ ತುರ್ತು ಆದ್ಯತೆ ಹೆಚ್ಚಿಸಿ ಅಧಿಕಾರಿಗಳ ಗಮನ ಬೇಗ ಸೆಳೆಯಲು ನೆರವಾಗುತ್ತದೆ."
                actions = ["ಸ್ಥಳೀಯ ಸಮಸ್ಯೆಗಳು", "ವರದಿ ಪರಿಶೀಲನೆ"]
            elif language == "Hindi":
                ans = "समस्या का समर्थन (Support) करने का अर्थ: पहले से दर्ज समस्या पर अपना समर्थन दर्ज करना। इससे डुप्लिकेट टिकट बनाए बिना समस्या की प्राथमिकता बढ़ती है और नगर निगम जल्दी कार्रवाई करता है।"
                actions = ["स्थानीय समस्याएं", "रिपोर्ट देखें"]
            else:
                ans = "Supporting an Issue: When you click 'Support', you corroborate that this problem affects you too. It increases the community priority score (0-100) and accelerates municipal dispatch without creating duplicate tickets."
                actions = ["Explore Issues", "View Priority Queue"]

            return {
                "answer": ans,
                "suggested_actions": actions,
                "helpful_links": ["/citizen/issues"],
                "is_fallback": True,
                "language": language
            }

        elif "priority" in q or "score" in q or "ಆದ್ಯತೆ" in q or "ಅಂಕ" in q or "प्राथमिकता" in q:
            if language == "Kannada":
                ans = "ಆದ್ಯತಾ ಅಂಕ (Priority Score 0-100): ಸಾರ್ವಜನಿಕ ಸುರಕ್ಷತೆ, ಅಪಘಾತಗಳು, ಗಾಯಗಳು, ಬಾಕಿ ಇರುವ ಸಮಯ (ದಿನಗಳು/ತಿಂಗಳುಗಳು) ಮತ್ತು ನಾಗರಿಕರ ಬೆಂಬಲದ ಆಧಾರದ ಮೇಲೆ ಕಟ್ಟುನಿಟ್ಟಾದ ಗಣಿತೀಯ ಸೂತ್ರದ ಮೂಲಕ ಲೆಕ್ಕಹಾಕಲಾಗುತ್ತದೆ (Critical, High, Medium, Low)."
                actions = ["ವಾರ್ಡ್ ಸಮಸ್ಯೆಗಳು", "ಪ್ರಗತಿ ಟ್ರ್ಯಾಕಿಂಗ್"]
            elif language == "Hindi":
                ans = "प्राथमिकता स्कोर (Priority Score 0-100): दुर्घटनाओं, चोटों, सुरक्षा खतरों, समस्या की अवधि और नागरिकों के समर्थन के आधार पर एक सटीक फॉर्मूले से तय किया जाता है (Critical, High, Medium, Low)।"
                actions = ["वार्ड समस्याएं", "प्रगति ट्रैकिंग"]
            else:
                ans = "Priority Score (0-100): Computed deterministically using safety risk severity, reported accidents/injuries, unresolved duration, and community support counts to rank issues objectively (Critical, High, Medium, Low)."
                actions = ["Explore Issues", "Track Progress"]

            return {
                "answer": ans,
                "suggested_actions": actions,
                "helpful_links": ["/citizen/issues", "/citizen/tracking"],
                "is_fallback": True,
                "language": language
            }

        # Default Greeting & Guide
        if language == "Kannada":
            ans = f"ನಮಸ್ಕಾರ! ನಾನು ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆ (MCC) ಸಿವಿಕ್‌ಕನೆಕ್ಟ್ AI ಮಾರ್ಗದರ್ಶಿ. {active_area} ಹಾಗೂ ಇಡೀ ಮೈಸೂರಿನ ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳ ಲೈವ್ ಮಾಹಿತಿ, ವರದಿ ಸಲ್ಲಿಕೆ, ಮತ್ತು ದುರಸ್ತಿ ಪ್ರಗತಿ ಕುರಿತು ನಿಮಗೆ ಸಹಾಯ ಮಾಡಲು ಸಿದ್ಧನಿದ್ದೇನೆ."
            actions = ["ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಿ", "ವಾರ್ಡ್ ಸಮಸ್ಯೆಗಳು", "ಪ್ರಗತಿ ಪರಿಶೀಲನೆ"]
        elif language == "Hindi":
            ans = f"नमस्ते! मैं मैसूर नगर निगम (MCC) सिविककनेक्ट AI गाइड हूँ। {active_area} और पूरे मैसूर की नागरिक समस्याओं की लाइव स्थिति, रिपोर्टिंग और प्रगति की जानकारी के लिए मैं आपकी सहायता कर सकता हूँ।"
            actions = ["समस्या रिपोर्ट करें", "वार्ड समस्याएं", "प्रगति देखें"]
        else:
            ans = f"Hello! I am your real-time CivicConnect AI Assistant for Mysuru Municipal Corporation (MCC). I can provide live ward statistics for {active_area}, guide problem reporting, explain priority scores, and track field repairs."
            actions = ["Report a Problem", "Explore Ward Issues", "Track Progress"]

        return {
            "answer": ans,
            "suggested_actions": actions,
            "helpful_links": ["/citizen/report", "/citizen/issues", "/citizen/complaints"],
            "is_fallback": True,
            "language": language
        }

    def enhance_complaint_draft(self, req: ComplaintEnhanceRequest) -> ComplaintEnhanceResponse:
        """
        Rewrites a rough or informal citizen complaint into a clear, structured municipal report
        without fabricating any facts, and highlights helpful missing details.
        """
        raw = (req.original_text or "").strip()
        lang = req.language or "English"

        def _heuristic_enhance() -> ComplaintEnhanceResponse:
            loc_parts = [p for p in [req.landmark, req.area] if p and p.strip()]
            loc_str = f" near {', '.join(loc_parts)}" if loc_parts else ""
            cleaned = raw.rstrip(".")
            if cleaned:
                cleaned = cleaned[0].upper() + cleaned[1:]
            missing: List[str] = []
            if not req.landmark and not any(k in raw.lower() for k in ("near", "opposite", "road", "cross", "school", "gate")):
                missing.append("Nearby prominent landmark (e.g. school, junction, or temple)")
            if not any(k in raw.lower() for k in ("day", "week", "month", "since", "yesterday", "today")):
                missing.append("Approximate duration of the problem")
            if not any(k in raw.lower() for k in ("accident", "fall", "skid", "injur", "danger", "safe", "dark")):
                missing.append("Any safety hazard or risk to commuters/pedestrians")

            if "kannada" in lang.lower():
                enhanced = f"ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆ ಗಮನಕ್ಕೆ{loc_str}: {cleaned}. ಸಾರ್ವಜನಿಕರ ಸುರಕ್ಷತೆಗಾಗಿ ದಯವಿಟ್ಟು ತಕ್ಷಣ ಪರಿಶೀಲಿಸಿ ಕ್ರಮ ಕೈಗೊಳ್ಳಿ."
            elif "hindi" in lang.lower():
                enhanced = f"मैसूर नगर निगम के ध्यानार्थ{loc_str}: {cleaned}। जन-सुरक्षा और सुगम आवागमन हेतु कृपया शीघ्र निरीक्षण कर आवश्यक कार्रवाई करें।"
            else:
                enhanced = f"Municipal service request{loc_str}: {cleaned}. Residents request timely site inspection and remediation to prevent public inconvenience or safety hazards."

            return ComplaintEnhanceResponse(
                enhanced_text=enhanced,
                detected_language=lang,
                suggested_missing_details=missing[:3],
                is_fallback=True
            )

        if not settings.is_groq_configured or not self.groq_client:
            return _heuristic_enhance()

        client = self.groq_client
        system_prompt = get_prompt("complaint_enhancement")
        user_content = (
            f"Citizen Draft: \"{raw}\"\n"
            f"Requested Language: {lang}\n"
            f"Area (if selected): {req.area or 'Not specified'}\n"
            f"Landmark (if selected): {req.landmark or 'Not specified'}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.2,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            enhanced = (data.get("enhanced_text") or "").strip()
            if not enhanced:
                return _heuristic_enhance()
            return ComplaintEnhanceResponse(
                enhanced_text=enhanced,
                detected_language=data.get("detected_language") or lang,
                suggested_missing_details=[str(x) for x in (data.get("suggested_missing_details") or [])[:3]],
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Complaint enhancement error: {e}")
            return _heuristic_enhance()

    def draft_official_response(self, req: OfficialResponseDraftRequest) -> OfficialResponseDraftResponse:
        """
        Generates a synchronized formal municipal notice and plain-language citizen explanation
        from an official's selected action type and brief notes.
        """
        lang = req.target_language or "English"
        action_labels = {
            "inspection_scheduled": "Field Inspection Scheduled",
            "work_order": "Repair Work Order Issued",
            "crew_dispatched": "Maintenance Crew Dispatched On-Site",
            "completed_verified": "Remediation Completed & Verified"
        }
        action_desc = action_labels.get(req.action_type, "Municipal Action Initiated")
        notes_text = (req.notes or "").strip()

        def _heuristic_draft() -> OfficialResponseDraftResponse:
            note_suffix = f" Operational notes: {notes_text}" if notes_text else ""
            official = (
                f"Mysuru City Corporation ({req.category or 'Engineering Division'}) — {action_desc} "
                f"for '{req.issue_title}' in {req.area or 'Mysuru'} (Priority: {(req.priority_level or 'medium').upper()}).{note_suffix}"
            )
            if "kannada" in lang.lower():
                simplified = f"ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆಯು '{req.issue_title}' ({req.area or 'ಮೈಸೂರು'}) ಸಮಸ್ಯೆಗೆ '{action_desc}' ಕ್ರಮವನ್ನು ಕೈಗೊಂಡಿದೆ.{(' ' + notes_text) if notes_text else ''}"
                points = [f"ಸ್ಥಿತಿ: {action_desc}", f"ಸ್ಥಳ: {req.area or 'ಮೈಸೂರು'}", "ನಾಗರಿಕರು ಟ್ರ್ಯಾಕಿಂಗ್ ಪುಟದಲ್ಲಿ ಪ್ರಗತಿ ನೋಡಬಹುದು"]
            elif "hindi" in lang.lower():
                simplified = f"मैसूर नगर निगम ने '{req.issue_title}' ({req.area or 'मैसूर'}) समस्या के लिए '{action_desc}' कार्रवाई शुरू कर दी है।{(' ' + notes_text) if notes_text else ''}"
                points = [f"कार्रवाई: {action_desc}", f"क्षेत्र: {req.area or 'मैसूर'}", "नागरिक ट्रैकिंग पेज पर प्रगति देख सकते हैं"]
            else:
                simplified = f"Update for residents: The municipal team has initiated '{action_desc}' for '{req.issue_title}' in {req.area or 'Mysuru'}.{(' ' + notes_text) if notes_text else ''}"
                points = [action_desc, f"Location: {req.area or 'Mysuru'}", "Live progress visible on tracking timeline"]

            return OfficialResponseDraftResponse(
                official_response=official,
                simplified_summary=simplified,
                key_action_points=points,
                is_fallback=True
            )

        if not settings.is_groq_configured or not self.groq_client:
            return _heuristic_draft()

        client = self.groq_client
        system_prompt = get_prompt("official_response_draft")
        user_content = (
            f"Issue Title: {req.issue_title}\n"
            f"Category: {req.category or 'General Civic Issue'}\n"
            f"Area: {req.area or 'Mysuru'}\n"
            f"Priority Level: {req.priority_level or 'medium'}\n"
            f"Selected Official Action: {action_desc}\n"
            f"Officer Notes: \"{notes_text or 'Standard municipal response'}\"\n"
            f"Target Language for Citizen Explanation: {lang}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.2,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            official = (data.get("official_response") or "").strip()
            simplified = (data.get("simplified_summary") or "").strip()
            if not official or not simplified:
                return _heuristic_draft()
            return OfficialResponseDraftResponse(
                official_response=official,
                simplified_summary=simplified,
                key_action_points=[str(x) for x in (data.get("key_action_points") or [action_desc])[:4]],
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Official response draft error: {e}")
            return _heuristic_draft()

    def generate_ward_briefing(self, req: WardBriefingRequest) -> WardBriefingResponse:
        """
        Generates a grounded AI executive briefing over live Mysuru ward or city-wide civic data.
        """
        from app.services.supabase_service import supabase_service

        target_area = (req.area or "Mysuru City-Wide").strip()
        lang = req.language or "English"

        try:
            all_issues = supabase_service.list_civic_issues(status="all", limit=50)
        except Exception as e:
            logger.warning(f"Failed to load issues for ward briefing: {e}")
            all_issues = []

        if req.area and req.area.lower() not in ("all", "mysuru", "mysore", "mysuru city-wide"):
            scoped = [i for i in all_issues if i.area and i.area.lower() == req.area.strip().lower()]
        else:
            scoped = all_issues

        active_issues = [
            i for i in scoped
            if (i.status.value if hasattr(i.status, "value") else str(i.status)).lower() not in ("completed", "rejected")
        ]
        critical_issues = [
            i for i in active_issues
            if (i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level)).lower() == "critical"
        ]
        high_issues = [
            i for i in active_issues
            if (i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level)).lower() == "high"
        ]

        sorted_active = sorted(active_issues, key=lambda x: x.priority_score or 0, reverse=True)
        top_items = [
            {
                "title": i.title,
                "area": i.area,
                "category": i.category,
                "priority_level": i.priority_level.value if hasattr(i.priority_level, "value") else str(i.priority_level),
                "priority_score": i.priority_score,
                "status": i.status.value if hasattr(i.status, "value") else str(i.status),
                "supporters": i.support_count
            }
            for i in sorted_active[:4]
        ]

        def _heuristic_briefing() -> WardBriefingResponse:
            top_risks = [
                f"{t['title']} ({t['area']}) — {t['priority_level'].upper()} ({t['priority_score']}/100)"
                for t in top_items[:3]
            ] or ["No active critical hazards currently logged."]

            if "kannada" in lang.lower():
                brief = f"{target_area} ವ್ಯಾಪ್ತಿಯಲ್ಲಿ ಪ್ರಸ್ತುತ {len(active_issues)} ಸಕ್ರಿಯ ನಾಗರಿಕ ಸಮಸ್ಯೆಗಳಿವೆ. ಇದರಲ್ಲಿ {len(critical_issues)} ಕ್ರಿಟಿಕಲ್ ಮತ್ತು {len(high_issues)} ಹೈ ಆದ್ಯತೆಯ ಪ್ರಕರಣಗಳಿವೆ."
                focus = f"{top_items[0]['title']} ({top_items[0]['area']}) ಗೆ ಆದ್ಯತೆಯ ಮೇರೆಗೆ ಸಿಬ್ಬಂದಿ ನಿಯೋಜಿಸಿ." if top_items else "ನಿಯಮಿತ ವಾರ್ಡ್ ಪರಿಶೀಲನೆ ಮುಂದುವರಿಸಿ."
            elif "hindi" in lang.lower():
                brief = f"{target_area} में वर्तमान में {len(active_issues)} सक्रिय नागरिक समस्याएं हैं, जिनमें {len(critical_issues)} क्रिटिकल और {len(high_issues)} उच्च प्राथमिकता वाले मामले शामिल हैं।"
                focus = f"सर्वप्रथम '{top_items[0]['title']}' ({top_items[0]['area']}) के त्वरित समाधान पर ध्यान दें।" if top_items else "नियमित वार्ड निगरानी जारी रखें।"
            else:
                brief = (
                    f"{target_area} currently tracks {len(active_issues)} active civic issues, "
                    f"including {len(critical_issues)} Critical and {len(high_issues)} High priority items requiring coordinated attention."
                )
                focus = (
                    f"Prioritize field crew dispatch and public updates for '{top_items[0]['title']}' in {top_items[0]['area']} (Score {top_items[0]['priority_score']}/100)."
                    if top_items else "Continue routine preventive ward inspections."
                )

            return WardBriefingResponse(
                area=target_area,
                executive_briefing=brief,
                top_risks=top_risks,
                recommended_focus=focus,
                total_active=len(active_issues),
                critical_count=len(critical_issues),
                is_fallback=True
            )

        if not settings.is_groq_configured or not self.groq_client:
            return _heuristic_briefing()

        client = self.groq_client
        system_prompt = get_prompt("ward_briefing")
        user_content = (
            f"Scope / Ward: {target_area}\n"
            f"Viewer Role: {req.role or 'corporation'}\n"
            f"Target Language: {lang}\n"
            f"Live Counts: total_scoped={len(scoped)}, active={len(active_issues)}, critical={len(critical_issues)}, high={len(high_issues)}\n"
            f"Top Priority Active Issues: {json.dumps(top_items, ensure_ascii=False)}\n"
        )

        try:
            completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=settings.GROQ_MODEL,
                temperature=0.2,
                response_format={"type": "json_object"}
            )
            data = json.loads(completion.choices[0].message.content)
            brief = (data.get("executive_briefing") or "").strip()
            if not brief:
                return _heuristic_briefing()
            return WardBriefingResponse(
                area=target_area,
                executive_briefing=brief,
                top_risks=[str(x) for x in (data.get("top_risks") or [])[:3]] or _heuristic_briefing().top_risks,
                recommended_focus=data.get("recommended_focus") or _heuristic_briefing().recommended_focus,
                total_active=len(active_issues),
                critical_count=len(critical_issues),
                is_fallback=False
            )
        except Exception as e:
            logger.error(f"Ward briefing error: {e}")
            return _heuristic_briefing()

ai_service = AIService()
