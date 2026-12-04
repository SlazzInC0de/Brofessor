import Link from 'next/link';
import { Handwritten } from '@/components/Handwritten';

export default function NotFound() {
  return (
    <main className="center-msg paper-bg not-found">
      <Handwritten text="Nothing on this board" size={34} maxWidth={480} />
      <p>This page does not exist. The lesson you are looking for may have been removed, or the link has a typo.</p>
      <p className="center-actions"><Link href="/" className="try-btn">Back to lessons</Link></p>
    </main>
  );
}
