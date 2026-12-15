/**
 * CivicConnect AI — useChatbot Hook
 * Manages conversational state, multi-turn memory, active language, and tool action dispatching.
 */

import { useState, useEffect, useCallback } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';
import { chatbotService, ChatMessage, ChatAction } from '../services/chatbotService';

function detectMessageLanguage(
  text: string,
  fallback: 'English' | 'Kannada' | 'Hindi'
): 'English' | 'Kannada' | 'Hindi' {
  if (/[\u0C80-\u0CFF]/.test(text)) return 'Kannada';
  if (/[\u0900-\u097F]/.test(text)) return 'Hindi';
  return fallback;
}

export function useChatbot() {
  const { user, profile } = useAuth();
  const { language: appLanguage } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();

  const resolvedRole = (profile?.role || user?.user_metadata?.role || 'citizen') as string;
  const resolvedName = (profile?.full_name || user?.user_metadata?.full_name || 'Resident') as string;
  const resolvedArea = (profile?.area || user?.user_metadata?.area || 'Gokulam') as string;
  const resolvedUserId = profile?.id || user?.id;

  const [isOpen, setIsOpen] = useState(false);
  const [activeLanguage, setActiveLanguage] = useState<'English' | 'Kannada' | 'Hindi'>('English');
  const [conversationId, setConversationId] = useState<string>(() => `conv_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [inputValue, setInputValue] = useState('');

  // Synchronize initial language with app language if supported
  useEffect(() => {
    if (appLanguage === 'Kannada') setActiveLanguage('Kannada');
    else if (appLanguage === 'Hindi') setActiveLanguage('Hindi');
    else setActiveLanguage('English');
  }, [appLanguage]);

  // Build or refresh welcome greeting when profile/language updates (before user sends first message)
  useEffect(() => {
    const hasUserTurn = messages.some((m) => m.sender === 'user');
    if (hasUserTurn) return;

    const roleName = resolvedRole === 'corporation' ? 'MCC Official' : (resolvedRole === 'worker' ? 'Field Crew' : 'Citizen');

    let greeting = `Hello ${resolvedName}! I am your real-time CivicConnect AI Assistant for Mysuru Municipal Corporation (MCC). Ask me about live issues in ${resolvedArea}, tracking repairs, or reporting problems.`;
    if (activeLanguage === 'Kannada') {
      greeting = `ನಮಸ್ಕಾರ ${resolvedName}! ನಾನು ಮೈಸೂರು ಮಹಾನಗರ ಪಾಲಿಕೆ (MCC) ಸಿವಿಕ್‌ಕನೆಕ್ಟ್ AI ಮಾರ್ಗದರ್ಶಿ. ${resolvedArea} ದ ಲೈವ್ ಸಮಸ್ಯೆಗಳು, ದೂರು ಸಲ್ಲಿಕೆ ಅಥವಾ ಕಾಮಗಾರಿ ಪ್ರಗತಿಯ ಬಗ್ಗೆ ತಿಳಿಯಲು ಕೇಳಿ.`;
    } else if (activeLanguage === 'Hindi') {
      greeting = `नमस्ते ${resolvedName}! मैं मैसूर नगर निगम (MCC) सिविककनेक्ट AI गाइड हूँ। ${resolvedArea} की समस्याओं, रिपोर्ट दर्ज करने या कार्य प्रगति के बारे में पूछें।`;
    }

    setMessages([
      {
        id: 'msg_welcome',
        sender: 'assistant',
        text: greeting,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        language: activeLanguage,
        sources: [{ type: 'system', label: `MCC Mysuru ${roleName} Channel` }]
      }
    ]);
  }, [resolvedRole, resolvedName, resolvedArea, activeLanguage, messages.length]);

  const sendMessage = useCallback(async (textToSend?: string) => {
    const text = (textToSend || inputValue).trim();
    if (!text || loading) return;

    const effectiveLanguage = detectMessageLanguage(text, activeLanguage);
    if (effectiveLanguage !== activeLanguage) {
      setActiveLanguage(effectiveLanguage);
    }

    const userMsg: ChatMessage = {
      id: `msg_user_${Date.now()}`,
      sender: 'user',
      text,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setMessages((prev) => [...prev, userMsg]);
    setInputValue('');
    setLoading(true);

    try {
      const response = await chatbotService.sendMessage({
        message: text,
        conversation_id: conversationId,
        language: effectiveLanguage,
        context: `Active route: ${location.pathname}`,
        role: resolvedRole,
        area: resolvedArea,
        user_id: resolvedUserId
      });

      const assistantMsg: ChatMessage = {
        id: `msg_asst_${Date.now()}`,
        sender: 'assistant',
        text: response.message,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        language: response.language,
        sources: response.sources,
        actions: response.actions
      };

      setMessages((prev) => [...prev, assistantMsg]);
    } catch {
      const errorMsg: ChatMessage = {
        id: `msg_err_${Date.now()}`,
        sender: 'assistant',
        text: effectiveLanguage === 'Kannada'
          ? 'ಕ್ಷಮಿಸಿ, ಲೈವ್ ಮಾಹಿತಿ ಪಡೆಯಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಪ್ರಯತ್ನಿಸಿ.'
          : (effectiveLanguage === 'Hindi'
            ? 'क्षमा करें, लाइव जानकारी प्राप्त करने में असमर्थ। कृपया पुनः प्रयास करें।'
            : "I'm unable to access the latest CivicConnect live information right now. Please try again."),
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        isError: true
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setLoading(false);
    }
  }, [inputValue, loading, conversationId, activeLanguage, location.pathname, resolvedRole, resolvedArea, resolvedUserId]);

  const handleActionClick = useCallback((action: ChatAction) => {
    if (action.url) {
      navigate(action.url);
      setIsOpen(false);
    }
  }, [navigate]);

  const clearHistory = useCallback(async () => {
    if (conversationId) {
      try {
        await chatbotService.resetConversation(conversationId);
      } catch (e) {
        // ignore
      }
    }
    const newId = `conv_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
    setConversationId(newId);
    setMessages([]);
  }, [conversationId]);

  return {
    isOpen,
    setIsOpen,
    activeLanguage,
    setActiveLanguage,
    messages,
    loading,
    inputValue,
    setInputValue,
    sendMessage,
    handleActionClick,
    clearHistory,
    userRole: resolvedRole,
    userName: resolvedName,
    userArea: resolvedArea
  };
}
