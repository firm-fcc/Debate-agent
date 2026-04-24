import { Link } from 'react-router-dom';

import styles from './ModeCard.module.css';

interface ModeCardProps {
  eyebrow: string;
  title: string;
  description: string;
  features: string[];
  to: string;
  actionText: string;
  accent: 'orange' | 'navy';
  onSelect: () => void;
}

export function ModeCard({
  eyebrow,
  title,
  description,
  features,
  to,
  actionText,
  accent,
  onSelect
}: ModeCardProps) {
  return (
    <article className={`${styles.card} ${accent === 'orange' ? styles.orange : styles.navy}`}>
      <div className={styles.cardHeader}>
        <span className={styles.eyebrow}>{eyebrow}</span>
        <h2 className={styles.title}>{title}</h2>
        <p className={styles.description}>{description}</p>
      </div>

      <ul className={styles.featureList}>
        {features.map((feature) => (
          <li key={feature} className={styles.featureItem}>
            {feature}
          </li>
        ))}
      </ul>

      <Link className={styles.action} to={to} onClick={onSelect}>
        {actionText}
      </Link>
    </article>
  );
}
