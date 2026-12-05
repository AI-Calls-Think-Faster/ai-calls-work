import teamLogo from '../assets/team-logo.jpg';
import './TeamBadge.css';

export function TeamBadge() {
  return (
    <div className="team-badge" aria-label="Команда Think Faster">
      <img
        src={teamLogo}
        alt="Логотип Think Faster"
        className="team-badge-logo"
        width={28}
        height={28}
      />
      <span className="team-badge-name">Think Faster</span>
    </div>
  );
}
