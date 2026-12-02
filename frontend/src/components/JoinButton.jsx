import { Video } from "lucide-react"
import { btnPrimary, btnSecondary } from "../lib/ui"
import { phase } from "../lib/time"

// One click opens the meeting link in a new tab. Highlighted from 10 minutes before the start.
export default function JoinButton({ meeting, className = "" }) {

  if (!meeting?.meet_link) return <span className="text-xs text-emerald-100/40">No meeting link added</span>

  const p = phase(meeting)
  const hot = p === "soon" || p === "live"

  return (
    <a href={meeting.meet_link} target="_blank" rel="noopener noreferrer"
      onClick={(e) => e.stopPropagation()}
      className={`${hot ? btnPrimary : btnSecondary} ${className}`}>
      <Video size={15} /> {p === "live" ? "Join now" : "Join"}
    </a>
  )
}
