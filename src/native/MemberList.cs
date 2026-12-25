// Windows read-only UI Automation. No input simulation and no global desktop searches.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Collections.Generic;
using System.Windows.Automation;
namespace Zhixu {
 internal sealed class Refused : Exception {
    internal readonly int Code;
    internal Refused(int code) { Code=code; }
 }
 internal static class MemberList {
    static readonly Regex title = new Regex(
        @"^(?:群成员(?:列表)?|群聊成员(?:列表)?|全部群成员|全体群成员|所有群成员|Group Members)(?:\s*\(\s*(\d{1,6})\s*(?:人)?\s*\))?$",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex invalid = new Regex(
        @"^(?:群公告|添加|移出|移除|添加成员|删除成员|邀请成员|群管理|管理群|查找群成员|搜索群成员|搜索|邀请|[+-]|" +
        @"(?:查看全部|查看更多|展开全部|展开更多|更多|收起)(?:群聊成员|群成员|成员)?(?:\s*\(\s*\d{1,6}\s*人?\s*\))?)$",
        RegexOptions.CultureInvariant);
    static Condition Role(ControlType type) {
        return new PropertyCondition(AutomationElement.ControlTypeProperty,type);
    }
    static string MemberName(int pid, int owner, ControlType role, string value) {
        if(owner!=pid)throw new Refused(12);
        if(role!=ControlType.ListItem && role!=ControlType.DataItem)throw new Refused(16);
        if(value==null || value.Any(char.IsControl))throw new Refused(16);
        var nick=value.Trim();
        if(nick.Length<1 || nick.Length>160)throw new Refused(16);
        // Normalize only for detecting UI labels and ellipses. Keep the supplied nickname.
        var marker=nick.Normalize(NormalizationForm.FormKC);
        if(invalid.IsMatch(marker) || marker.Contains("..."))throw new Refused(16);
        return nick;
    }
    // Some providers expose only the visible rows as children. Enumerate this
    // exact list's logical items without selecting, scrolling or realizing any.
    // UIA runtime IDs are used only to detect a loop inside a single pass.
    static string[] ReadItems(ItemContainerPattern items,int pid,int expected,List<string> visible) {
        if(items==null || visible.Count==0)throw new Refused(15);
        var all=new List<string>(expected);
        var seen=new HashSet<string>(StringComparer.Ordinal);
        AutomationElement previous=null;
        int verified=0;
        while(true) {
            var entry=items.FindItemByProperty(previous,null,null);
            if(entry==null)break;
            if(all.Count>=expected)throw new Refused(15);
            var id=entry.GetRuntimeId();
            if(id==null || id.Length==0 || !seen.Add(string.Join(".",id)))throw new Refused(17);
            var c=entry.Current;
            var name=MemberName(pid,c.ProcessId,c.ControlType,c.Name);
            if(verified<visible.Count && name==visible[verified])verified++;
            all.Add(name);
            previous=entry;
        }
        if(all.Count!=expected)throw new Refused(15);
        if(verified!=visible.Count)throw new Refused(17);
        return all.ToArray();
    }
    internal static string[] ReadOnce(IntPtr handle, int pid, int expected) {
        if (handle==IntPtr.Zero || pid<=0 || expected<2 || expected>3000) throw new Refused(11);
        var window=AutomationElement.FromHandle(handle);
        if(window==null || window.Current.ProcessId!=pid || window.Current.NativeWindowHandle!=handle.ToInt32())throw new Refused(12);
        var roles = new OrCondition(Role(ControlType.List),Role(ControlType.DataGrid),Role(ControlType.Group));
        var containers=window.FindAll(TreeScope.Descendants,roles);
        AutomationElement chosen=null;
        foreach (AutomationElement node in containers) {
            var c=node.Current;
            if(c.ProcessId!=pid || c.IsOffscreen || !c.IsEnabled)continue;
            var label=(c.Name??"").Trim().Normalize(NormalizationForm.FormKC);
            var hit=title.Match(label);
            if(!hit.Success)continue;
            if(hit.Groups[1].Success && int.Parse(hit.Groups[1].Value)!=expected)throw new Refused(15);
            if(chosen!=null)throw new Refused(14);
            chosen=node;
        }
        if(chosen==null)throw new Refused(13);
        var request = new CacheRequest();
        request.Add(AutomationElement.NameProperty);
        request.Add(AutomationElement.ControlTypeProperty);
        request.Add(AutomationElement.ProcessIdProperty);
        request.TreeScope=TreeScope.Element;
        request.AutomationElementMode=AutomationElementMode.None;
        var names=new List<string>();
        using (request.Activate()) {
            var children=chosen.FindAll(TreeScope.Children,Condition.TrueCondition);
            foreach(AutomationElement child in children) {
                var c=child.Cached;
                names.Add(MemberName(pid,c.ProcessId,c.ControlType,c.Name));
                if(names.Count>expected)throw new Refused(15);
            }
        }
        // Matching the visible row count alone is inconclusive when the provider
        // can also enumerate unseen rows (including more than the header says).
        object provider;
        if(chosen.TryGetCurrentPattern(ItemContainerPattern.Pattern,out provider))
            return ReadItems(provider as ItemContainerPattern,pid,expected,names);
        if(names.Count!=expected)throw new Refused(15);
        return names.ToArray();
    }
    internal static string[] ReadStable(IntPtr hwnd,int pid,int n) {
        var first=ReadOnce(hwnd,pid,n);
        var last=ReadOnce(hwnd,pid,n);
        if(!first.SequenceEqual(last,StringComparer.Ordinal))throw new Refused(17);
        return first;
    }
    internal static void WriteNames(TextWriter output,string[] names) {
        foreach(var nickname in names)
            output.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(nickname)));
    }
    // Only loopback host-supplied numeric window parameters. Names are never command arguments.
    [MTAThread] public static int Main(string[] args) {
        try {
            int pid,n;long handle;
            if(args.Length!=3 || !long.TryParse(args[0],out handle) ||
                !int.TryParse(args[1],out pid) || !int.TryParse(args[2],out n) || pid<=0)return 11;
            using(var client=Process.GetProcessById(pid)) {
                string exe=client.ProcessName.ToLowerInvariant();
                if(exe!="wechat" && exe!="weixin")return 12;
                var names=ReadStable(new IntPtr(handle),pid,n);
                if(client.HasExited)return 12;
                using(var output=new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false))) {
                    WriteNames(output,names);
                }
            }
            return 0;
        } catch(Refused e) { return e.Code; }
          catch(Exception) { return 18; }
    }
 }
}
