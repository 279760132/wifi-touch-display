on run
    set helperPath to (POSIX path of (path to home folder)) & ".config/companion-screen-mac/display.py"
    set helper to "/usr/bin/python3 " & quoted form of helperPath & " "
    try
        set currentState to do shell script helper & "status"
        set choice to button returned of (display dialog currentState & return & return & "连接会打开接收端的扩展桌面。断开会将窗口收回到 Mac。" buttons {"取消", "断开", "连接"} default button "连接" cancel button "取消" with title "Companion Screen" with icon note)
        if choice is "连接" then
            set taskName to "connect"
        else
            set taskName to "disconnect"
        end if
        set messageText to do shell script helper & taskName
        display dialog messageText buttons {"好"} default button "好" with title "Companion Screen" giving up after 8
    on error detail number errorNumber
        if errorNumber is not -128 then display dialog detail buttons {"好"} default button "好" with title "Companion Screen" with icon caution
    end try
end run
