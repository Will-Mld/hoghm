package dev.hoghm.idea;

import java.awt.Font;
import java.awt.Component;
import java.awt.Container;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;
import dev.hoghm.idea.core.Model;
import dev.hoghm.idea.core.Parser;
import javax.swing.SwingUtilities;
import javax.swing.UIManager;
import javax.swing.plaf.FontUIResource;

/** Standalone Swing check; this does not start IDEA. */
public final class TextAreaChecks {
    public static void main(String[] args) throws Exception {
        SwingUtilities.invokeAndWait(()->{
            UIManager.put("Label.font",new FontUIResource(Font.SERIF,Font.PLAIN,19));
            HoghmTextArea area=new HoghmTextArea("unchanged",2,24);
            check(area,"initial");
            UIManager.put("Label.font",new FontUIResource(Font.SANS_SERIF,Font.BOLD,17));
            area.updateUI();
            check(area,"after updateUI");
            if(!"unchanged".equals(area.getText())) throw new AssertionError("Text changed after updateUI");
            UIManager.put("TextField.background",java.awt.Color.DARK_GRAY);UIManager.put("Component.borderColor",java.awt.Color.LIGHT_GRAY);
            area.inputStyle();if(!java.awt.Color.DARK_GRAY.equals(area.getBackground()) || area.getBorder()==null)throw new AssertionError("Input colors or border missing");
            UIManager.put("TextField.background",java.awt.Color.BLACK);area.updateUI();
            if(!java.awt.Color.BLACK.equals(area.getBackground()) || area.getBorder()==null || !"unchanged".equals(area.getText()))throw new AssertionError("Input style must follow the theme");
            UIManager.put("Label.foreground",java.awt.Color.BLUE);HoghmLabelArea result=new HoghmLabelArea();result.setText("Home: one\nVersion: two\nProgram: three");
            if(result.isEditable() || !result.getLineWrap() || result.getBorder()!=null || result.isOpaque() || !java.awt.Color.BLUE.equals(result.getForeground()))throw new AssertionError("Result must look like a wrapping label");
            UIManager.put("Label.foreground",java.awt.Color.RED);result.updateUI();check(result,"result after updateUI");
            if(!java.awt.Color.RED.equals(result.getForeground()) || !result.getText().contains("\nVersion: two"))throw new AssertionError("Result must follow the theme and retain text");
            AtomicReference<String> selected=new AtomicReference<>();
            HoghmDashboard dashboard=new HoghmDashboard(selected::set);
            Model.Run a=new Model.Run("a","a","First","RUNNING","running","alive",null,null,0,null);
            Model.Run b=new Model.Run("b","b","Second","WAITING_FOR_MAIN","waiting","alive",null,null,1,null);
            Model.View view=Parser.view("{\"status\":\"RUNNING\",\"statusWord\":\"running\",\"steps\":[{\"step\":\"x\",\"title\":\"Work\",\"state\":\"RUNNING\"}]}");
            dashboard.update(List.of(a,b),Map.of("a",view,"b",view));
            if(count(dashboard,"hoghm.dashboard.card")!=2) throw new AssertionError("Expected two workflow cards");
            javax.swing.JScrollPane dashboardScroll=(javax.swing.JScrollPane)find(dashboard,"hoghm.dashboard.scroll");
            dashboard.setSize(800,260);layout(dashboard);layout(dashboard);
            for(Component card:((Container)dashboardScroll.getViewport().getView()).getComponents()) if(card.getY()+card.getHeight()>dashboardScroll.getViewport().getHeight()) throw new AssertionError("Two cards must fit a low panel without scrolling: "+card.getBounds()+" in "+dashboardScroll.getViewport().getSize());
            javax.swing.JButton open=(javax.swing.JButton)find(dashboard,"hoghm.dashboard.open");open.doClick();
            if(!"a".equals(selected.get())) throw new AssertionError("Open did not select the first workflow");
            dashboard.update(List.of(a,b),Map.of("a",view,"b",view));
            if(count(dashboard,"hoghm.dashboard.card")!=2) throw new AssertionError("Refresh duplicated cards");
            dashboard.update(List.of(b),Map.of("b",view));
            if(count(dashboard,"hoghm.dashboard.card")!=1) throw new AssertionError("Finished card was not removed");
        });
        System.out.println("PASS label font follows theme changes and preserves text");
        System.out.println("PASS dashboard shows, opens and refreshes multiple workflow cards");
    }
    private static void layout(Container c) {
        c.doLayout();
        for(Component x:c.getComponents()) if(x instanceof Container child) layout(child);
    }
    private static Component find(Component c,String name) {
        if(name.equals(c.getName())) return c;
        if(c instanceof Container parent) for(Component child:parent.getComponents()) { Component match=find(child,name);if(match!=null)return match; }
        return null;
    }
    private static int count(Component c,String name) {
        int n=name.equals(c.getName())?1:0;
        if(c instanceof Container parent) for(Component child:parent.getComponents()) n+=count(child,name);
        return n;
    }
    private static void check(HoghmTextArea area,String phase) {
        Font expected=UIManager.getFont("Label.font"), actual=area.getFont();
        if(!expected.getFamily().equals(actual.getFamily()) || expected.getStyle()!=actual.getStyle() || expected.getSize()!=actual.getSize())
            throw new AssertionError(phase+": expected "+expected+", got "+actual);
    }
}
