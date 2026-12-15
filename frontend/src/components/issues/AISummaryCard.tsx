import React from 'react';
import { Sparkles, Info } from 'lucide-react';
import { Card } from '../common/Card';
import { useLanguage } from '../../context/LanguageContext';
import { useTranslatedText } from '../../hooks/useTranslatedText';

export interface AISummaryCardProps {
  summary: string;
}

export const AISummaryCard: React.FC<AISummaryCardProps> = ({ summary }) => {
  const { language, t } = useLanguage();
  const translatedSummary = useTranslatedText(summary, language);

  if (!summary) return null;

  return (
    <Card
      style={{
        backgroundColor: '#f0fdfa',
        border: '1.5px solid #99f6e4',
        padding: '1.25rem',
        marginBottom: '1.5rem'
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Sparkles size={16} color="#0d9488" />
          <span style={{ fontSize: '0.85rem', fontWeight: 700, color: '#0f766e' }}>
            {t.aiSummaryTitle}
          </span>
        </div>
        <span style={{ fontSize: '0.75rem', color: '#0d9488', opacity: 0.9 }}>
          {t.automatedTriageSynthesis}
        </span>
      </div>

      <p style={{ fontSize: '0.925rem', color: '#134e4a', lineHeight: 1.55 }}>
        {translatedSummary}
      </p>

      <div style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '0.75rem', color: '#0d9488', marginTop: '8px' }}>
        <Info size={13} />
        <span>{t.aiSummaryFootnote}</span>
      </div>
    </Card>
  );
};
