import { Fragment } from 'react';
import { parseRichTextSegments } from './index';

export interface RichTextProps {
  text: string;
}

/** Renders whitelisted `<b>` and `<br/>` segments via React elements without dangerouslySetInnerHTML. */
export function RichText({ text }: RichTextProps) {
  const segments = parseRichTextSegments(text);
  return (
    <>
      {segments.map((seg, idx) => {
        if (seg.kind === 'break') {
          return <br key={idx} />;
        }
        if (seg.bold) {
          return <strong key={idx} className="font-semibold text-gold-pale">{seg.text}</strong>;
        }
        return <Fragment key={idx}>{seg.text}</Fragment>;
      })}
    </>
  );
}
