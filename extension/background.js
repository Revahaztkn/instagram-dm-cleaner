// The toolbar button shows or hides the panel, or opens Instagram's messages.
chrome.action.onClicked.addListener(async (tab) => {
  try {
    if (await chrome.tabs.sendMessage(tab.id, "toggle")) return;
  } catch { /* not an Instagram tab, or it was open before the extension was installed */ }
  chrome.tabs.create({ url: "https://www.instagram.com/direct/inbox/" });
});
