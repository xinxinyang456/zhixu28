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
 internal static class PanelScroll {
    static void Check(bool condition,string label) {
        if(!condition)throw new Exception(label);
        Console.WriteLine("PASS " + label);
    }
    static ListBox MakeList(string label,int size, bool duplicate=false) {
        var list=new ListBox{Width=180,Height=91};
        AutomationProperties.SetName(list,label);
        VirtualizingStackPanel.SetIsVirtualizing(list,true);
        for(int i=0;i<size;i++) {
            var name=duplicate && i==1?"Sample0000":"Sample"+i.ToString("D4");
            if(i==519)name="合成小舟";
            var item=new ListBoxItem { Content=name }; AutomationProperties.SetName(item,name);list.Items.Add(item);
        }
        return list;
    }
    [STAThread] public static int Main() {
        Console.OutputEncoding=new System.Text.UTF8Encoding(false);
        int exit=1;
        var application=new Application();
        var window=new Window{Title="Virtualized synthetic membership, 26.1",Opacity=0,ShowInTaskbar=false,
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
                var control=AutomationElement.FromHandle(handle).FindFirst(TreeScope.Descendants,new PropertyCondition(AutomationElement.NameProperty,"群成员（520）"));
                Func<int> visible=()=>control.FindAll(TreeScope.Children,System.Windows.Automation.Condition.TrueCondition).Count;
                int initial=visible();
                Check(initial>0 && initial<520, "partial children "+initial+"/520 in virtual panel");
                Check((bool)control.GetCurrentPropertyValue(AutomationElement.IsItemContainerPatternAvailableProperty),"logical row provider is present");
                var timer=Stopwatch.StartNew();
                var values=MemberList.ReadStable(handle,pid,520);
                Console.WriteLine("two full passes, ms "+timer.ElapsedMilliseconds);
                Check(visible()==initial,"same visible row count after read");
                Check(values.Select((nick,i)=>nick==(i==519?"合成小舟":i==1?"Sample0000":"Sample"+i.ToString("D4"))).All(x=>x),"all row names and order verified");
                bool unchanged=false;
                ui(()=>unchanged=group.SelectedIndex==-1 && group.ItemContainerGenerator.ContainerFromIndex(519)==null && group.ItemContainerGenerator.ContainerFromIndex(0)!=null);
                Check(unchanged,"read did not select or scroll to end");
                Check(values.Length==520 && values[519]=="合成小舟","all 520 including offscreen, other list ignored");
                using (var stream=new System.IO.FileStream("fixture-names.b64",System.IO.FileMode.CreateNew))
                using (var writer=new System.IO.StreamWriter(stream,new System.Text.UTF8Encoding(false))) {
                    MemberList.WriteNames(writer,values);
                }
                Check(values[0]==values[1],"same nickname not merged");
                Check(rejection(519)==15,"panel count mismatch rejected");
                ui(()=>AutomationProperties.SetName(group,"群成员列表"));
                Check(rejection(521)==15,"incomplete controls rejected");
                Check(rejection(initial)==15,"matching visible count cannot mask extra logical items");
                ui(()=>AutomationProperties.SetName(other,"群成员"));
                Check(rejection(520)==14,"two same panels rejected");
                ui(()=>AutomationProperties.SetName(other,"消息"));
                ui(()=>AutomationProperties.SetName((ListBoxItem)group.Items[100],"查看全部群成员"));
                Check(rejection(520)==16,"button text rejected");
                ui(()=>AutomationProperties.SetName(group,"最近联系人"));
                Check(rejection(520)==13,"no contacts or message list fallback");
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

