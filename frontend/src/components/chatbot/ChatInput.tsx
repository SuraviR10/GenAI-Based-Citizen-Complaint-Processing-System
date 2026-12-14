import React, { useRef, useEffect, useState } from 'react';
import { Send, Loader2, Mic, MicOff } from 'lucide-react';

interface ChatInputProps {
  value: string;
  onChange: (val: string) => void;
  onSend: () => void;
  loading: boolean;
  language: 'English' | 'Kannada' | 'Hindi';
  area: string;
}

export const ChatInput: React.FC<ChatInputProps> = ({
  value,
  onChange,
  onSend,
  loading,
  language,
  area
}) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const recognitionRef = useRef<any>(null);
  const [isListening, setIsListening] = useState(false);

  const speechSupported =
    typeof window !== 'undefined' &&
    Boolean((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);

  useEffect(() => {
    inputRef.current?.focus();
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {}
    };
  }, []);

  const toggleVoiceInput = () => {
    if (!speechSupported) return;
    if (isListening) {
      try {
        recognitionRef.current?.stop();
      } catch {}
      setIsListening(false);
      return;
    }

    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    const recognition = new SpeechRec();
    recognition.lang = language === 'Kannada' ? 'kn-IN' : language === 'Hindi' ? 'hi-IN' : 'en-IN';
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onresult = (event: any) => {
      const transcript = event?.results?.[0]?.[0]?.transcript;
      if (transcript) {
        onChange(value ? `${value} ${transcript}` : transcript);
      }
      setIsListening(false);
    };
    recognition.onerror = () => setIsListening(false);
    recognition.onend = () => setIsListening(false);

    recognitionRef.current = recognition;
    setIsListening(true);
    recognition.start();
  };

  const getPlaceholder = () => {
    if (language === 'Kannada') {
      return `${area} ದ ಸಮಸ್ಯೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ... (ಉದಾ: ರಸ್ತೆ ಗುಂಡಿ, ದೂರುಗಳು)`;
    }
    if (language === 'Hindi') {
      return `${area} की समस्याओं के बारे में पूछें... (उदा: गड्ढे, शिकायतें)`;
    }
    return `Ask about ${area} issues, complaints, repairs...`;
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <div className="civic-chat-input-bar">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSend();
        }}
        style={{ display: 'flex', alignItems: 'center', gap: '8px' }}
      >
        <input
          ref={inputRef}
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={isListening ? 'Listening...' : getPlaceholder()}
          disabled={loading}
          className="civic-chat-input-field"
        />
        {speechSupported && (
          <button
            type="button"
            onClick={toggleVoiceInput}
            disabled={loading}
            title={isListening ? 'Stop voice input' : `Speak in ${language}`}
            aria-label="Toggle voice input"
            style={{
              padding: '10px',
              borderRadius: '12px',
              border: isListening ? '1px solid #ef4444' : '1px solid #cbd5e1',
              backgroundColor: isListening ? '#fee2e2' : '#f8fafc',
              color: isListening ? '#dc2626' : '#475569',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center'
            }}
          >
            {isListening ? <MicOff size={18} /> : <Mic size={18} />}
          </button>
        )}
        <button
          type="submit"
          disabled={loading || !value.trim()}
          className="civic-chat-send-btn"
          aria-label="Send message"
        >
          {loading ? (
            <Loader2 size={18} className="animate-spin" />
          ) : (
            <Send size={18} />
          )}
        </button>
      </form>
      <div style={{ marginTop: '2px', textAlign: 'center', fontSize: '0.65rem', color: '#94a3b8' }}>
        Grounded in live Mysore City Corporation (MCC) data.
      </div>
    </div>
  );
};
