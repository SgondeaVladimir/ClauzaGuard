import type { ExtensionMessage } from "../types";

// Open Chrome's native Side Panel when the user clicks the toolbar icon
chrome.runtime.onInstalled.addListener(() => {
  if (chrome.sidePanel?.setPanelBehavior) {
    void chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
  }
});

chrome.runtime.onStartup.addListener(() => {
  if (chrome.sidePanel?.setPanelBehavior) {
    void chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
  }
});

// Listen for passive legal-page detection notifications from content scripts
chrome.runtime.onMessage.addListener(
  (message: ExtensionMessage, sender, sendResponse) => {
    if (message.type === "LEGAL_PAGE_DETECTED" && sender.tab?.id) {
      const tabId = sender.tab.id;
      if (message.isLegal) {
        void chrome.action.setBadgeText({ tabId, text: "!" });
        void chrome.action.setBadgeBackgroundColor({
          tabId,
          color: "#f59e0b",
        });
      } else {
        void chrome.action.setBadgeText({ tabId, text: "" });
      }
      sendResponse({ ok: true });
      return true;
    }
    return false;
  },
);
