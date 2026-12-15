/**
 * CivicConnect AI — Frontend Chatbot Service
 * Typed client for interacting with the backend GenAI chatbot API (/api/chat).
 */

import { api } from '../lib/api';
import { getAreaLabel, getPriorityLabel, getStatusLabel, LanguageCode } from '../lib/i18n';

export interface ChatAction {
  type: 'navigate' | 'action';
  label: string;
  url?: string;
  action_id?: string;
}

export interface ChatSource {
  type: string;
  label: string;
  status?: string;
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: string;
  language?: string;
  sources?: ChatSource[];
  actions?: ChatAction[];
  isError?: boolean;
}

export interface ChatRequest {
  message: string;
  conversation_id?: string;
  language?: string;
  context?: string;
  role?: string;
  area?: string;
  user_id?: string;
}

export interface ChatResponse {
  message: string;
  language: string;
  sources: ChatSource[];
  actions: ChatAction[];
  conversation_id: string;
}

export class ChatbotApiService {
  async sendMessage(data: ChatRequest): Promise<ChatResponse> {
    try {
      const extraHeaders: Record<string, string> = {};
      if (data.area) extraHeaders['X-User-Area'] = data.area;
      if (data.role) extraHeaders['X-User-Role'] = data.role;
      if (data.user_id) extraHeaders['X-User-Id'] = data.user_id;

      return await api.request<ChatResponse>('/api/chat', {
        method: 'POST',
        headers: extraHeaders,
        body: JSON.stringify({
          message: data.message,
          conversation_id: data.conversation_id,
          language: data.language,
          context: data.context
        })
      });
    } catch {
      // Fallback to live Supabase + client router when /api/chat is unreachable
      const detectedLang = /[\u0C80-\u0CFF]/.test(data.message)
        ? 'Kannada'
        : /[\u0900-\u097F]/.test(data.message)
        ? 'Hindi'
        : (data.language || 'English');
      const isKn = detectedLang.toLowerCase().includes('kannada');
      const isHi = detectedLang.toLowerCase().includes('hindi');
      const role = (data.role || 'citizen').toLowerCase();
      const area = data.area || 'Gokulam';
      const q = data.message.toLowerCase().trim();
      const convId = data.conversation_id || `conv_fallback_${Date.now()}`;

      const langCode: LanguageCode = isKn ? 'Kannada' : isHi ? 'Hindi' : 'English';

      const formatFallbackIssue = (i: { title: string; area: string; priority_level: string; status: string }) => {
        const locArea = getAreaLabel(i.area, langCode);
        const locPrio = getPriorityLabel(i.priority_level, langCode);
        const locStatus = getStatusLabel(i.status, langCode);
        if (isKn) return `• ${i.title} (${locArea}) — ${locPrio}, ಸ್ಥಿತಿ: ${locStatus}`;
        if (isHi) return `• ${i.title} (${locArea}) — ${locPrio}, स्थिति: ${locStatus}`;
        return `• ${i.title} (${locArea}) — ${locPrio}, Status: ${locStatus}`;
      };

      try {
        const defaultActions: ChatAction[] = role === 'worker'
          ? [{ type: 'navigate', label: isKn ? '📋 ನನ್ನ ಕೆಲಸಗಳು' : isHi ? '📋 मेरे कार्य' : '📋 View Task Queue', url: '/worker' }]
          : role === 'corporation'
          ? [
              { type: 'navigate', label: isKn ? '🏛️ ಆದ್ಯತಾ ಟ್ರಯೇಜ್' : isHi ? '🏛️ प्राथमिकता कतार' : '🏛️ Priority Triage', url: '/corporation' },
              { type: 'navigate', label: isKn ? '👷 ಸಿಬ್ಬಂದಿ' : isHi ? '👷 कार्यकर्ता' : '👷 Field Crews', url: '/corporation/workers' }
            ]
          : [
              { type: 'navigate', label: isKn ? '📝 ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಿ' : isHi ? '📝 समस्या रिपोर्ट करें' : '📝 Report a Problem', url: '/citizen/report' },
              { type: 'navigate', label: isKn ? '📋 ಸಮಸ್ಯೆಗಳು' : isHi ? '📋 समस्याएं देखें' : '📋 Explore Issues', url: '/citizen/issues' }
            ];

        // 1. Worker personal tasks fallback
        if (role === 'worker' && data.user_id && /(task|work|assigned|priority|ಕಾರ್ಯ|ಕೆಲಸ|काम|कार्य)/i.test(q)) {
          const tasks = await api.listWorkerTasks(data.user_id).catch(() => []);
          const msg = tasks.length > 0
            ? (isKn
                ? `ನಿಮ್ಮ ನಿಯೋಜಿತ MCC ಕೆಲಸಗಳು (${tasks.length}):\n\n`
                : isHi
                ? `आपके आवंटित MCC कार्य (${tasks.length}):\n\n`
                : `Your Assigned MCC Tasks (${tasks.length} total):\n\n`) +
              tasks.slice(0, 5).map(t => formatFallbackIssue(t)).join('\n')
            : (isKn
                ? 'ನಿಮ್ಮ ಸರದಿಯಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಬಾಕಿ ಕೆಲಸಗಳಿಲ್ಲ.'
                : isHi
                ? 'आपकी कार्य सूची में वर्तमान में कोई लंबित कार्य नहीं है।'
                : 'You currently have no pending tasks in your worker queue.');
          return { message: msg, language: detectedLang, sources: [{ type: 'database', label: 'Live Worker Queue', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        // 2. Citizen personal complaints fallback
        if (data.user_id && /(my complaint|my report|i reported|i filed|ನನ್ನ ದೂರು|ನನ್ನ ವರದಿ|मेरी शिकायत)/i.test(q)) {
          const mine = await api.listMyComplaints(data.user_id).catch(() => []);
          const msg = mine.length > 0
            ? (isKn
                ? `ನೀವು ಸಲ್ಲಿಸಿರುವ ದೂರುಗಳು (${mine.length}):\n\n`
                : isHi
                ? `आपके द्वारा दर्ज शिकायतें (${mine.length}):\n\n`
                : `Your Submitted Complaints (${mine.length}):\n\n`) +
              mine.slice(0, 5).map(c => `• ${c.original_text.slice(0, 75)} (${c.area}) — ${c.status}`).join('\n')
            : (isKn
                ? 'ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಯಾವುದೇ ದೂರುಗಳು ದಾಖಲಾಗಿಲ್ಲ. ಹೊಸ ಸಮಸ್ಯೆ ಸಲ್ಲಿಸಲು Report a Problem ಬಳಸಿ.'
                : isHi
                ? 'आपके खाते में अभी कोई शिकायत दर्ज नहीं है। नई शिकायत के लिए Report a Problem का उपयोग करें।'
                : 'No complaints found on your account yet. Use Report a Problem to file one.');
          return { message: msg, language: detectedLang, sources: [{ type: 'database', label: 'Your Complaint History', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        // 3. Knowledge / Formula / Guidelines questions
        if (/(priority|score|how.*calculat|formula|how.*report|how.*submit|support|upvote|ಆದ್ಯತೆ|ಪ್ರಾಮುಖ್ಯತೆ|ಹೇಗೆ|ಬೆಂಬಲ|प्राथमिकता|कैसे|समर्थन)/i.test(q) && !/(area|problems in|issues in|our area|my area|gokulam|kuvempunagar|vijayanagar|ಪ್ರದೇಶ|ಕ್ಷೇತ್ರ|क्षेत्र)/i.test(q)) {
          const assistRes = await api.askCivicAssistant({
            query: data.message,
            context: data.context,
            language: detectedLang,
            role,
            area,
            user_id: data.user_id
          });
          return {
            message: assistRes.answer,
            language: assistRes.language || detectedLang,
            sources: [{ type: 'rag_knowledge_base', label: 'MCC Civic Guidelines', status: 'success' }],
            actions: defaultActions,
            conversation_id: convId
          };
        }

        // 4. Direct live Supabase query for area issues, topic searches, and status questions
        const allIssues = await api.listIssues({ status: 'all', limit: 30 }).catch(() => []);
        const knownWards = ['Gokulam', 'Kuvempunagar', 'Vijayanagar', 'Hebbal', 'Jayalakshmipuram', 'Saraswathipuram', 'Nazarbad', 'JP Nagar', 'Vontikoppal', 'Dattagalli', 'Yadavagiri', 'Bannimantap', 'Siddhartha Layout', 'Chamundipuram'];
        const namedWard = knownWards.find(w => q.includes(w.toLowerCase()));
        const isAreaQuery = Boolean(namedWard) || /(our area|my area|this area|near me|nearby|local|ward|issues in|problems in|ಪ್ರದೇಶ|ಬಡಾವಣೆ|ನಮ್ಮ|क्षेत्र|हमारे|मेरे क्षेत्र)/i.test(q);
        const targetArea = namedWard || area;

        if (isAreaQuery) {
          const areaMatches = allIssues.filter(i => i.area?.toLowerCase().includes(targetArea.toLowerCase()) || targetArea.toLowerCase().includes((i.area || '').toLowerCase()));
          const listToShow = areaMatches.length > 0 ? areaMatches : allIssues;
          const locTargetArea = getAreaLabel(targetArea, langCode);
          const header = areaMatches.length > 0
            ? (isKn
                ? `${locTargetArea} (ಮೈಸೂರು) ಲೈವ್ ಸಮಸ್ಯೆಗಳು (${areaMatches.length}):`
                : isHi
                ? `${locTargetArea} (मैसूर) की लाइव समस्याएं (${areaMatches.length}):`
                : `Live Civic Issues in ${locTargetArea}, Mysuru (${areaMatches.length} reported):`)
            : (isKn
                ? `${locTargetArea} ನಲ್ಲಿ ನೇರ ಸಮಸ್ಯೆಗಳಿಲ್ಲ. ಮೈಸೂರಿನ ಸಕ್ರಿಯ ಸಮಸ್ಯೆಗಳು (${allIssues.length}):`
                : isHi
                ? `${locTargetArea} में कोई सीधा मामला नहीं मिला। मैसूर की सक्रिय समस्याएं (${allIssues.length}):`
                : `No open issues matched ${locTargetArea} directly. Active issues across Mysuru (${allIssues.length}):`);
          const msg = listToShow.length > 0
            ? `${header}\n\n` + listToShow.slice(0, 6).map(formatFallbackIssue).join('\n')
            : (isKn
                ? `${targetArea} ನಲ್ಲಿ ಪ್ರಸ್ತುತ ಯಾವುದೇ ಸಮಸ್ಯೆಗಳು ದಾಖಲಾಗಿಲ್ಲ.`
                : isHi
                ? `${targetArea} में वर्तमान में कोई समस्या दर्ज नहीं है।`
                : `No civic issues are currently recorded in ${targetArea}.`);
          return { message: msg, language: detectedLang, sources: [{ type: 'database', label: `Live ${areaMatches.length > 0 ? targetArea : 'Mysuru'} Records`, status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        const multilingualTokenMap: Array<[RegExp, string[]]> = [
          [/ನೀರು|ಜಲ|पानी|जल/i, ['water', 'pipe', 'leak']],
          [/ಒಳಚರಂಡಿ|ಚರಂಡಿ|नाली|सीवेज/i, ['sewage', 'drain', 'manhole']],
          [/ರಸ್ತೆ|ಗುಂಡಿ|सड़क|गड्ढ/i, ['road', 'pothole', 'footpath']],
          [/ಕಸ|ತ್ಯಾಜ್ಯ|कचरा|कूड़ा/i, ['garbage', 'waste', 'sanitation']],
          [/ದೀಪ|ಬೀದಿದೀಪ|ವಿದ್ಯುತ್|लाइट|बिजली/i, ['light', 'streetlight', 'electricity', 'wire']]
        ];
        const expandedTokens: string[] = [];
        for (const [rx, words] of multilingualTokenMap) {
          if (rx.test(q)) expandedTokens.push(...words);
        }
        const asciiTokens = q.replace(/[^a-z0-9\s]/g, ' ').split(/\s+/).filter(w => w.length >= 3 && !['what', 'are', 'the', 'any', 'problems', 'issues', 'reported', 'issued', 'open', 'active', 'show', 'list', 'there', 'status', 'how', 'many', 'about', 'tell'].includes(w));
        const topicKeywords = [...expandedTokens, ...asciiTokens];
        const topicMatches = topicKeywords.length > 0
          ? allIssues.filter(i => {
              const hay = `${i.title} ${i.description} ${i.category} ${i.area} ${i.status}`.toLowerCase();
              return topicKeywords.some(tok => hay.includes(tok));
            })
          : allIssues;

        if (topicMatches.length > 0 && /(problem|issue|water|road|pothole|garbage|light|drain|sewage|status|active|open|list|show|what|which|how many|any|ಸಮಸ್ಯೆ|ಸ್ಥಿತಿ|ನೀರು|ರಸ್ತೆ|ಗುಂಡಿ|ಕಸ|ದೀಪ|समस्या|स्थिति|पानी|सड़क|गड्ढ|कचरा|लाइट)/i.test(q)) {
          const header = isKn
            ? `ಮೈಸೂರಿನ ಲೈವ್ ಸಮಸ್ಯೆಗಳು (${topicMatches.length}):`
            : isHi
            ? `मैसूर की लाइव समस्याएं (${topicMatches.length}):`
            : `Live Civic Issues in Mysuru (${topicMatches.length} matching):`;
          const msg = `${header}\n\n` + topicMatches.slice(0, 6).map(formatFallbackIssue).join('\n');
          return { message: msg, language: detectedLang, sources: [{ type: 'database', label: 'Live Mysuru Civic Database', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        const assistRes = await api.askCivicAssistant({
          query: data.message,
          context: data.context,
          language: detectedLang,
          role,
          area,
          user_id: data.user_id
        });

        return {
          message: assistRes.answer,
          language: assistRes.language || detectedLang,
          sources: [{ type: 'database', label: `Live ${area} Civic Records`, status: 'success' }],
          actions: defaultActions,
          conversation_id: convId
        };
      } catch {
        return {
          message: isKn
            ? `ನಮಸ್ಕಾರ! ${area} ದ ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳನ್ನು ಪರಿಶೀಲಿಸಲು ಅಥವಾ ಹೊಸ ದೂರು ದಾಖಲಿಸಲು ಕೆಳಗಿನ ಆಯ್ಕೆಗಳನ್ನು ಬಳಸಿ.`
            : isHi
            ? `नमस्ते! ${area} की नागरिक समस्याओं को देखने या नई शिकायत दर्ज करने के लिए नीचे दिए गए विकल्पों का उपयोग करें।`
            : `Hello! You can browse live civic issues in ${area} or submit a new report using the quick actions below.`,
          language: detectedLang,
          sources: [{ type: 'system', label: 'CivicConnect Local Assistant' }],
          actions: [
            { type: 'navigate', label: isKn ? '📝 ಸಮಸ್ಯೆ ವರದಿ ಮಾಡಿ' : isHi ? '📝 समस्या रिपोर्ट करें' : '📝 Report a Problem', url: '/citizen/report' },
            { type: 'navigate', label: isKn ? '📋 ಸಮಸ್ಯೆಗಳು' : isHi ? '📋 समस्याएं देखें' : '📋 Explore Issues', url: '/citizen/issues' }
          ],
          conversation_id: convId
        };
      }
    }
  }

  async resetConversation(conversation_id: string): Promise<void> {
    await api.request('/api/chat/reset', {
      method: 'POST',
      body: JSON.stringify({ conversation_id })
    });
  }
}

export const chatbotService = new ChatbotApiService();
