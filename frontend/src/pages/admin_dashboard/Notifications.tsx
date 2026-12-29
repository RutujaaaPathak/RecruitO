import { SignalPanel } from "./MLSignals";
import Records from "./Records";
import { useState, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { CheckCheck } from "lucide-react";
import { EmptyState, Notice, PageHeader, Panel, Placeholder, Tabs, Tag } from "../../components/system";
import { button } from "../../components/system/styles";
import {
  fetchNotifications,
  markNotificationRead,
  markAllNotificationsRead,
} from "../../lib/notifications";
import { when } from "./adminRequests";

interface Notification {
  id: number;
  title: string;
  description: string;
  type: "application" | "interview" | "assessment" | "system";
  time: string;
  read: boolean;
}

export default function Notifications() {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [params, setParams] = useSearchParams();
  const view = params.get("view") ?? "messages";
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let mounted = true;
    fetchNotifications()
      .then((items) => {
        if (!mounted) return;
        setNotifications(
          items.map((n) => ({
            id: n.id,
            title: n.title,
            description: n.message,
            type: n.type,
            time: when(n.created_at),
            read: n.read,
          }))
        );
      })
      .catch((e) => {
        if (mounted)
          setError(
            e instanceof Error ? e.message : "Failed to load notifications"
          );
      })
      .finally(() => mounted && setLoading(false));
    return () => {
      mounted = false;
    };
  }, []);

  const unreadCount = notifications.filter((n) => !n.read).length;

  const onMarkRead = async (id: number) => {
    try {
      await markNotificationRead(id);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to mark the notification as read"
      );
      return;
    }
    setNotifications((notes) =>
      notes.map((n) => (n.id === id ? { ...n, read: true } : n))
    );
  };

  const onMarkAllRead = async () => {
    try {
      await markAllNotificationsRead();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Failed to mark notifications as read"
      );
      return;
    }
    setNotifications((notes) => notes.map((n) => ({ ...n, read: true })));
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Notifications" text="Your messages, unusual activity and candidate ranking alerts." />
      <Tabs label="Notifications" items={[["messages", unreadCount ? `Messages (${unreadCount} unread)` : "Messages"], ["platform", "Platform alerts"], ["ranking", "Ranking alerts"]]} active={view} go={(to) => setParams({ view: to }, { replace: true })} />
      {view === "ranking" && <SignalPanel />}
      {view === "platform" && <Records section="alerts" part />}

      {view === "messages" && <section aria-labelledby="messages" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="messages" className="text-[17px] font-semibold tracking-[-0.015em]">Recent recruitment activity</h2>
            <p className="mt-1 text-sm text-soft">{unreadCount} unread</p>
          </div>
          {unreadCount > 0 && (
            <button type="button" onClick={onMarkAllRead} className={button.secondary}><CheckCheck size={16} aria-hidden />Mark all read</button>
          )}
        </div>

        {error && <Notice tone="bad">{error}</Notice>}
        {loading ? (
          <div role="status"><span className="sr-only">Loading notifications...</span><Placeholder className="h-40" /></div>
        ) : notifications.length === 0 ? (
          !error && <EmptyState title="No notifications yet." />
        ) : (
          <Panel className="overflow-hidden">
            <ul className="divide-y divide-line">
              {notifications.map((note) => (
                <li key={note.id}>
                  <button type="button" onClick={() => onMarkRead(note.id)} className="rc-focus flex w-full items-start gap-3 px-5 py-4 text-left text-sm transition-colors hover:bg-sunken/60">
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2"><span className="font-medium">{note.title}</span><Tag><span className="capitalize">{note.type}</span></Tag>{!note.read && <Tag tone="brand">New</Tag>}</span>
                      <span className="mt-1 block text-soft [overflow-wrap:anywhere]">{note.description}</span>
                      <span className="mt-1 block text-sm text-faint tabular-nums">{note.time}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </section>}
    </div>
  );
}
