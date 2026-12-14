import React, { useState } from 'react';
import { Globe, Sparkles, Wand2, Lightbulb } from 'lucide-react';
import { Textarea } from '../common/Textarea';
import { Button } from '../common/Button';
import { useLanguage } from '../../context/LanguageContext';
import { api } from '../../lib/api';

export interface Step1DescribeProps {
  description: string;
  onChangeDescription: (value: string) => void;
  language: string;
  onChangeLanguage: (lang: string) => void;
  error?: string;
}

export const Step1Describe: React.FC<Step1DescribeProps> = ({
  description,
  onChangeDescription,
  language,
  onChangeLanguage,
  error
}) => {
  const { t } = useLanguage();
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [suggestedDetails, setSuggestedDetails] = useState<string[]>([]);

  const handleEnhanceWithAI = async () => {
    if (!description.trim() || description.trim().length < 5 || isEnhancing) return;
    setIsEnhancing(true);
    try {
      const res = await api.enhanceComplaintDraft({
        original_text: description,
        language
      });
      if (res.enhanced_text) {
        onChangeDescription(res.enhanced_text);
      }
      setSuggestedDetails(res.suggested_missing_details || []);
    } finally {
      setIsEnhancing(false);
    }
  };

  const languageOptions = [
    { label: 'English', value: 'English' },
    { label: 'ಕನ್ನಡ (Kannada)', value: 'Kannada' },
    { label: 'हिन्दी (Hindi)', value: 'Hindi' },
    { label: 'Other', value: 'Other' }
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Title & Subtitle */}
      <div>
        <h2 style={{ fontSize: '1.35rem', fontWeight: 800, color: 'var(--color-primary-800)', marginBottom: '4px' }}>
          {t.step1Title}
        </h2>
        <p style={{ fontSize: '0.9rem', color: 'var(--color-text-muted)' }}>
          {t.step1Subtitle}
        </p>
      </div>

      {/* Language Selector Bar */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          flexWrap: 'wrap',
          padding: '10px 14px',
          backgroundColor: 'var(--color-bg-subtle)',
          borderRadius: 'var(--radius-md)',
          border: '1px solid var(--color-border)'
        }}
      >
        <Globe size={18} color="var(--color-accent-600)" />
        <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--color-primary-800)' }}>
          {t.step1WritingIn}
        </span>
        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
          {languageOptions.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => onChangeLanguage(opt.value)}
              style={{
                padding: '4px 10px',
                borderRadius: 'var(--radius-full)',
                border: language === opt.value ? '1.5px solid var(--color-accent-500)' : '1px solid var(--color-border)',
                backgroundColor: language === opt.value ? 'var(--color-accent-100)' : 'var(--color-bg-card)',
                color: language === opt.value ? 'var(--color-accent-600)' : 'var(--color-text-secondary)',
                fontSize: '0.8rem',
                fontWeight: language === opt.value ? 700 : 500,
                cursor: 'pointer',
                transition: 'all var(--transition-fast)'
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Textarea + AI Enhancement Action */}
      <div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '6px' }}>
          <Button
            type="button"
            variant="outline"
            size="sm"
            leftIcon={<Wand2 size={14} />}
            isLoading={isEnhancing}
            disabled={description.trim().length < 5}
            onClick={handleEnhanceWithAI}
          >
            Enhance Draft with AI
          </Button>
        </div>

        <Textarea
          label={t.step1Title}
          placeholder={t.step1Placeholder}
          value={description}
          onChange={(e) => onChangeDescription(e.target.value)}
          error={error}
          isRequired
          style={{ minHeight: '160px', fontSize: '1rem' }}
          maxCharacters={1000}
          helperText={t.step1Subtitle}
        />

        {suggestedDetails.length > 0 && (
          <div
            style={{
              marginTop: '10px',
              padding: '10px 14px',
              backgroundColor: '#eff6ff',
              border: '1px solid #bfdbfe',
              borderRadius: 'var(--radius-md)',
              fontSize: '0.8rem',
              color: '#1e40af'
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700, marginBottom: '4px' }}>
              <Lightbulb size={14} /> AI Suggestions to Strengthen Your Report:
            </div>
            <ul style={{ margin: '0 0 0 18px', padding: 0 }}>
              {suggestedDetails.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* AI Triage Note / Tips */}
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: '10px',
          padding: '12px 14px',
          backgroundColor: '#f0fdfa',
          border: '1px solid #ccfbf1',
          borderRadius: 'var(--radius-md)',
          fontSize: '0.825rem',
          color: '#0f766e'
        }}
      >
        <Sparkles size={18} color="#0d9488" style={{ flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong>{t.step1TipsTitle}</strong>
          <ul style={{ margin: '4px 0 0 16px', padding: 0 }}>
            <li>{t.step1Tip1}</li>
            <li>{t.step1Tip2}</li>
            <li>{t.step1Tip3}</li>
          </ul>
        </div>
      </div>
    </div>
  );
};
