-- scrape_tab.applescript
-- Pure AppleScript utility to extract text, HTML, or execute JS in Google Chrome tabs.
-- Usage:
--   osascript scrape_tab.applescript "gemini.google.com" "text"
--   osascript scrape_tab.applescript "ACTIVE" "text"
--   osascript scrape_tab.applescript "LIST" ""

on run argv
    set targetMode to "ACTIVE"
    set formatMode to "text"
    
    if (count of argv) > 0 then
        set targetMode to item 1 of argv
    end if
    if (count of argv) > 1 then
        set formatMode to item 2 of argv
    end if
    
    if targetMode is "LIST" then
        return listTabs()
    else if targetMode is "ACTIVE" then
        return extractActive(formatMode)
    else
        return extractByUrl(targetMode, formatMode)
    end if
end run

on listTabs()
    tell application "Google Chrome"
        set tabList to ""
        set winIndex to 1
        repeat with w in windows
            set tabIndex to 1
            repeat with t in tabs of w
                set tabList to tabList & "[" & winIndex & "," & tabIndex & "] " & (title of t) & " - " & (URL of t) & linefeed
                set tabIndex to tabIndex + 1
            end repeat
            set winIndex to winIndex + 1
        end repeat
        return tabList
    end tell
end listTabs

on getJS(formatMode)
    if formatMode is "html" then
        return "document.documentElement.outerHTML"
    else
        return "document.body.innerText"
    end if
end getJS

on extractActive(formatMode)
    set jsCode to getJS(formatMode)
    tell application "Google Chrome"
        if not (exists front window) then
            return "ERROR: No Chrome window found"
        end if
        tell active tab of front window
            try
                return execute javascript jsCode
            on error errMsg
                return "ERROR: " & errMsg
            end try
        end tell
    end tell
end extractActive

on extractByUrl(urlSubstring, formatMode)
    set jsCode to getJS(formatMode)
    tell application "Google Chrome"
        repeat with w in windows
            repeat with t in tabs of w
                if (URL of t contains urlSubstring) then
                    try
                        return execute t javascript jsCode
                    on error errMsg
                        return "ERROR: " & errMsg
                    end try
                end if
            end repeat
        end repeat
        return "ERROR: No tab found matching " & urlSubstring
    end tell
end extractByUrl

