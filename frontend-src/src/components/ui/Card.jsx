// Ledger Card (DESIGN_SYSTEM.md §6.5). Never nest cards.
const BASE = 'bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)]'

export const cardClass = (className = '', padded = true) => `${BASE} ${padded ? 'p-5' : ''} ${className}`

export default function Card({ as: Tag = 'section', title, action, padded = true, className = '', children, ...rest }) {
  return (
    <Tag className={cardClass(className, padded)} {...rest}>
      {(title || action) && (
        <div className={`flex items-center justify-between gap-3 mb-4 ${padded ? '' : 'px-5 pt-5'}`}>
          {title && <h3 className="text-[15px] leading-[22px] font-semibold text-text-primary">{title}</h3>}
          {action}
        </div>
      )}
      {children}
    </Tag>
  )
}
