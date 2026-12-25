// Compile separately, never in the delivered reader. Just one transparent synthetic HWND.
using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Automation;
using System.Windows.Interop;
using System.Windows.Threading;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace Zhixu {
 internal static class PanelFixture {
    static void Check(bool condition,string label) {
        if(!condition)throw new Exception(label);
        Console.WriteLine("PASS " + label);
    }
    static ListBox MakeList(string label,int size, bool duplicate=false) {
        var list=new ListBox{Width=180,Height=91};
        AutomationProperties.SetName(list,label);
        VirtualizingStackPanel.SetIsVirtualizing(list,false);
        for(int i=0;i<size;i++) {
            var name=duplicate && i==1?"Sample0000":"Sample"+i.ToString("D4");
            var item=new ListBoxItem { Content=name }; AutomationProperties.SetName(item,name);list.Items.Add(item);
        }
        return list;
    }
    [STAThread] public static int Main() {
        int exit=1;
        var application=new Application();
        var window=new Window{Title="Synthetic 26 member test",Opacity=0,ShowInTaskbar=false,
            ShowActivated=false,WindowStyle=WindowStyle.None,Width=460,Height=330};
        var host=new StackPanel();
        var other=MakeList("消息",3);
        var group=MakeList("群成员（520）",520,true);
        host.Children.Add(other);host.Children.Add(group);window.Content=host;
        window.ContentRendered+=(s,e)=>{
            var handle=new WindowInteropHelper(window).Handle;
            int pid=Process.GetCurrentProcess().Id;
            Console.WriteLine("isolated WPF pid="+pid);
            var watchdog=new DispatcherTimer{Interval=TimeSpan.FromSeconds(48)};
            watchdog.Tick+=(a,b)=>{watchdog.Stop();Console.WriteLine("FAIL timeout");window.Close();};
            watchdog.Start();
            Task.Factory.StartNew(()=>{
              try {
                Action<Action> ui=work=>window.Dispatcher.Invoke(new Action(()=>{work();window.UpdateLayout();}));
                Func<int,int> rejection=n=>{try{MemberList.ReadStable(handle,pid,n);return 0;}catch(Refused f){return f.Code;}};
                var values=MemberList.ReadStable(handle,pid,520);
                Check(values.Length==520 && values[519]=="Sample0519","all 520 including offscreen, other list ignored");
                Check(values[0]==values[1],"same nickname not merged");
                Check(rejection(519)==15,"panel count mismatch rejected");
                ui(()=>AutomationProperties.SetName(group,"群成员列表"));
                Check(rejection(521)==15,"incomplete controls rejected");
                ui(()=>AutomationProperties.SetName(other,"群成员"));
                Check(rejection(520)==14,"two same panels rejected");
                ui(()=>AutomationProperties.SetName(other,"消息"));
                ui(()=>AutomationProperties.SetName((ListBoxItem)group.Items[100],"查看全部群成员"));
                Check(rejection(520)==16,"button text rejected");
                ui(()=>AutomationProperties.SetName(group,"最近联系人"));
                Check(rejection(520)==13,"no contacts or message list fallback");
                // Keep the marker matrix independent of full panel traversal costs.
                ui(()=>{host.Children.Remove(group);AutomationProperties.SetName(other,"群成员列表");});
                int index=0;
                foreach(var marker in new [] {"查看全部","查看全部(520)","展开全部","查看更多群成员",
                        "展开更多群成员（520人）","合成某…","合成某...","合成某．．．","合成某\n"}) {
                    ui(()=>AutomationProperties.SetName((ListBoxItem)other.Items[0],marker));
                    Check(rejection(3)==16,"fold, truncation or control rejected #"+(++index));
                }
                ui(()=>AutomationProperties.SetName((ListBoxItem)other.Items[0],"Ａ查看全部同学"));
                Check(MemberList.ReadOnce(handle,pid,3)[0]=="Ａ查看全部同学","real nickname not normalized or blocked");
                Check(MemberList.Main(new string[]{handle.ToString(),pid.ToString(),"520"})==12,"production entry rejects synthetic process");
                exit=0;
              } catch(Exception f) { Console.WriteLine("FAIL "+f.ToString());if(f is Refused)Console.WriteLine("refused "+((Refused)f).Code); }
              finally { window.Dispatcher.BeginInvoke(new Action(()=>{watchdog.Stop();window.Close();})); }
            });
        };
        application.Run(window);return exit;
    }
 }
}
