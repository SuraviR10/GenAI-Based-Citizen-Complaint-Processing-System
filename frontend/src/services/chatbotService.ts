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
      // Fallback to live Supabase + assistant endpoint when /api/chat is unreachable
      const lang = data.language || 'English';
      const role = data.role || 'citizen';
      const area = data.area || 'Gokulam';
      const convId = data.conversation_id || `conv_fallback_${Date.now()}`;

      try {
        const [assistRes, areaIssues] = await Promise.all([
          api.askCivicAssistant({
            query: data.message,
            context: data.context,
            language: lang,
            role,
            area,
            user_id: data.user_id
          }),
          api.listIssues({ area, status: 'all', limit: 6 }).catch(() => [])
        ]);

        let issues = areaIssues;
        let issueScopeLabel = area;
        if (issues.length === 0) {
          issues = await api.listIssues({ status: 'all', limit: 6 }).catch(() => []);
          issueScopeLabel = 'Mysuru';
        }

        let message = assistRes.answer;
        if (issues.length > 0 && /area|issue|near|problem|issued|report|open|active|local|ward|happen|what|show|list|ಪ್ರದೇಶ|ಸಮಸ್ಯೆ|समस्या|क्षेत्र/i.test(data.message)) {
          const topList = issues.slice(0, 4).map(i => `• ${i.title} (${i.area}) — ${i.priority_level.toUpperCase()}, ${i.status}`).join('\n');
          message = `${message}\n\nLive issues in ${issueScopeLabel}:\n${topList}`;
        }

        const actions: ChatAction[] = (assistRes.helpful_links || []).slice(0, 2).map((url, idx) => ({
          type: 'navigate',
          label: assistRes.suggested_actions?.[idx] || 'Open Page',
          url: url.startsWith('/') ? url : `/${url}`
        }));

        return {
          message,
          language: assistRes.language || lang,
          sources: [{ type: 'database', label: `Live ${area} Civic Records`, status: 'success' }],
          actions,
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
