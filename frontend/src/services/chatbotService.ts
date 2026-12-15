/**
 * CivicConnect AI — Frontend Chatbot Service
 * Typed client for interacting with the backend GenAI chatbot API (/api/chat).
 */

import { api } from '../lib/api';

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
      const lang = data.language || 'English';
      const role = (data.role || 'citizen').toLowerCase();
      const area = data.area || 'Gokulam';
      const q = data.message.toLowerCase().trim();
      const convId = data.conversation_id || `conv_fallback_${Date.now()}`;

      try {
        const defaultActions: ChatAction[] = role === 'worker'
          ? [{ type: 'navigate', label: '📋 View Task Queue', url: '/worker' }]
          : role === 'corporation'
          ? [{ type: 'navigate', label: '🏛️ Priority Triage', url: '/corporation' }, { type: 'navigate', label: '👷 Field Crews', url: '/corporation/workers' }]
          : [{ type: 'navigate', label: '📝 Report a Problem', url: '/citizen/report' }, { type: 'navigate', label: '📋 Explore Issues', url: '/citizen/issues' }];

        // 1. Worker personal tasks fallback
        if (role === 'worker' && data.user_id && /(task|work|assigned|priority|ಕಾರ್ಯ|ಕೆಲಸ|काम|कार्य)/i.test(q)) {
          const tasks = await api.listWorkerTasks(data.user_id).catch(() => []);
          const msg = tasks.length > 0
            ? `Your Assigned MCC Tasks (${tasks.length} total):\n\n` + tasks.slice(0, 5).map(t => `• ${t.title} (${t.area}) — Status: ${t.status}, Priority: ${t.priority_level.toUpperCase()}`).join('\n')
            : 'You currently have no pending tasks in your worker queue.';
          return { message: msg, language: lang, sources: [{ type: 'database', label: 'Live Worker Queue', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        // 2. Citizen personal complaints fallback
        if (data.user_id && /(my complaint|my report|i reported|i filed|ನನ್ನ ದೂರು|मेरी शिकायत)/i.test(q)) {
          const mine = await api.listMyComplaints(data.user_id).catch(() => []);
          const msg = mine.length > 0
            ? `Your Submitted Complaints (${mine.length}):\n\n` + mine.slice(0, 5).map(c => `• ${c.original_text.slice(0, 75)} (${c.area}) — Status: ${c.status}`).join('\n')
            : 'No complaints found on your account yet. Use Report a Problem to file one.';
          return { message: msg, language: lang, sources: [{ type: 'database', label: 'Your Complaint History', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        // 3. Knowledge / Formula / Guidelines questions
        if (/(priority|score|how.*calculat|formula|how.*report|how.*submit|support|upvote|ಆದ್ಯತೆ|ಪ್ರಾಮುಖ್ಯತೆ|ಹೇಗೆ|प्राथमिकता|कैसे)/i.test(q) && !/(area|problems in|issues in|our area|my area|gokulam|kuvempunagar|vijayanagar)/i.test(q)) {
          const assistRes = await api.askCivicAssistant({
            query: data.message,
            context: data.context,
            language: lang,
            role,
            area,
            user_id: data.user_id
          });
          return {
            message: assistRes.answer,
            language: assistRes.language || lang,
            sources: [{ type: 'rag_knowledge_base', label: 'MCC Civic Guidelines', status: 'success' }],
            actions: defaultActions,
            conversation_id: convId
          };
        }

        // 4. Direct live Supabase query for area issues, topic searches, and status questions
        const allIssues = await api.listIssues({ status: 'all', limit: 30 }).catch(() => []);
        const knownWards = ['Gokulam', 'Kuvempunagar', 'Vijayanagar', 'Hebbal', 'Jayalakshmipuram', 'Saraswathipuram', 'Nazarbad', 'JP Nagar', 'Vontikoppal', 'Dattagalli', 'Yadavagiri', 'Bannimantap', 'Siddhartha Layout', 'Chamundipuram'];
        const namedWard = knownWards.find(w => q.includes(w.toLowerCase()));
        const isAreaQuery = Boolean(namedWard) || /(our area|my area|this area|near me|nearby|local|ward|issues in|problems in|ಪ್ರದೇಶ|ಬಡಾವಣೆ|क्षेत्र)/i.test(q);
        const targetArea = namedWard || area;

        if (isAreaQuery) {
          const areaMatches = allIssues.filter(i => i.area?.toLowerCase().includes(targetArea.toLowerCase()) || targetArea.toLowerCase().includes((i.area || '').toLowerCase()));
          const listToShow = areaMatches.length > 0 ? areaMatches : allIssues;
          const header = areaMatches.length > 0
            ? `Live Civic Issues in ${targetArea}, Mysuru (${areaMatches.length} reported):`
            : `No open issues matched ${targetArea} directly. Active issues across Mysuru (${allIssues.length}):`;
          const msg = listToShow.length > 0
            ? `${header}\n\n` + listToShow.slice(0, 6).map(i => `• ${i.title} (${i.area}) — Priority: ${i.priority_level.toUpperCase()}, Status: ${i.status}`).join('\n')
            : `No civic issues are currently recorded in ${targetArea}.`;
          return { message: msg, language: lang, sources: [{ type: 'database', label: `Live ${areaMatches.length > 0 ? targetArea : 'Mysuru'} Records`, status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        const topicKeywords = q.replace(/[^a-z0-9\s]/g, ' ').split(/\s+/).filter(w => w.length >= 3 && !['what', 'are', 'the', 'any', 'problems', 'issues', 'reported', 'issued', 'open', 'active', 'show', 'list', 'there', 'status', 'how', 'many', 'about', 'tell'].includes(w));
        const topicMatches = topicKeywords.length > 0
          ? allIssues.filter(i => {
              const hay = `${i.title} ${i.description} ${i.category} ${i.area} ${i.status}`.toLowerCase();
              return topicKeywords.some(tok => hay.includes(tok));
            })
          : allIssues;

        if (topicMatches.length > 0 && /(problem|issue|water|road|pothole|garbage|light|drain|sewage|status|active|open|list|show|what|which|how many|any)/i.test(q)) {
          const msg = `Live Civic Issues in Mysuru (${topicMatches.length} matching):\n\n` +
            topicMatches.slice(0, 6).map(i => `• ${i.title} (${i.area}) — Priority: ${i.priority_level.toUpperCase()}, Status: ${i.status}`).join('\n');
          return { message: msg, language: lang, sources: [{ type: 'database', label: 'Live Mysuru Civic Database', status: 'success' }], actions: defaultActions, conversation_id: convId };
        }

        const assistRes = await api.askCivicAssistant({
          query: data.message,
          context: data.context,
          language: lang,
          role,
          area,
          user_id: data.user_id
        });

        return {
          message: assistRes.answer,
          language: assistRes.language || lang,
          sources: [{ type: 'database', label: `Live ${area} Civic Records`, status: 'success' }],
          actions: defaultActions,
          conversation_id: convId
        };
      } catch {
        return {
          message: lang === 'Kannada'
            ? `ನಮಸ್ಕಾರ! ${area} ದ ಸಾರ್ವಜನಿಕ ಸಮಸ್ಯೆಗಳನ್ನು ಪರಿಶೀಲಿಸಲು ಅಥವಾ ಹೊಸ ದೂರು ದಾಖಲಿಸಲು ಕೆಳಗಿನ ಆಯ್ಕೆಗಳನ್ನು ಬಳಸಿ.`
            : lang === 'Hindi'
            ? `नमस्ते! ${area} की नागरिक समस्याओं को देखने या नई शिकायत दर्ज करने के लिए नीचे दिए गए विकल्पों का उपयोग करें।`
            : `Hello! You can browse live civic issues in ${area} or submit a new report using the quick actions below.`,
          language: lang,
          sources: [{ type: 'system', label: 'CivicConnect Local Assistant' }],
          actions: [
            { type: 'navigate', label: '📝 Report a Problem', url: '/citizen/report' },
            { type: 'navigate', label: '📋 Explore Issues', url: '/citizen/issues' }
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
