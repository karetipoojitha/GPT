import { MenuIcon } from './Icons'

// The frame every page except the chat shares: a header with the page title (and, on
// small screens, a button that opens the sidebar) above a scrolling content area.
export default function PageLayout({ title, onOpenSidebar, className, children }) {
  return (
    <main className="chat dashboard">
      <header className="chat-header">
        <button className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <h1 className="chat-title">{title}</h1>
      </header>
      <div className="thread">
        <div className={className ? `dash-inner ${className}` : 'dash-inner'}>{children}</div>
      </div>
    </main>
  )
}
