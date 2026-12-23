package dev.hoghm.idea;

import dev.hoghm.idea.core.Model;
import java.util.List;
import java.util.Objects;

/** A plan before it starts, in the words of its user: what was wished, what is different, each step, and what it costs. */
final class HoghmReview {
    private static final int LONG=600;
    private HoghmReview() {}

    static void fill(Column body,Model.Item item,Model.View view) {
        Model.Review plan=item.review();
        Model.Workspace space=view.workspace();
        if(space!=null && !space.talk().isEmpty()) talk(body,space.talk());
        else if(space!=null && space.task()!=null && !space.task().isBlank()) wish(body,space.task());
        else if(item.text()!=null && !item.text().isBlank() && !item.text().equals(item.title())) body.add(new MarkdownPane(item.text(),true));
        if(!plan.changed().isEmpty()) changed(body,plan.changed());
        if(plan.costs()!=null) body.add(HoghmLabelArea.colored(plan.costs(),"grey"));
        section(body,"What will be done");
        int number=0;
        for(Model.PlanStep step:plan.steps()) body.add(step(step,++number));
        if(!plan.decides().isEmpty()) {
            section(body,"What you decide on the way");
            body.add(new HoghmLabelArea(String.join(", ",plan.decides())+"."));
        }
    }

    private static void section(Column body,String title) { body.add(Ui.title(title)); }

    /** How the wish became this plan. */
    private static void talk(Column body,List<Model.Talk> talk) {
        for(Model.Talk t:talk) {
            boolean you="you".equals(t.who());
            Bubble bubble=new Bubble(you?"you":"",you?1:-1);
            bubble.setName("hoghm.review.talk");
            bubble.add(Ui.hint(you?"You":"Main"));
            bubble.add(new MarkdownPane(t.text(),true));
            body.add(bubble);
        }
    }

    private static void wish(Column body,String task) {
        section(body,"What you want");
        if(task.length()<=LONG) body.add(new MarkdownPane(task.strip(),false));
        else {
            String begin=task.strip().lines().filter(x->!x.isBlank()).findFirst().orElse("");
            body.add(new Fold(begin.replaceFirst("^#+ *",""),"hoghm.review.task",null,()->new MarkdownPane(task,false)));
        }
    }

    private static void changed(Column body,List<String> changed) {
        Bubble bubble=new Bubble("waits",0);
        bubble.setName("hoghm.review.changed");
        bubble.add(Ui.title("What is different from the plan before"));
        for(String line:changed) bubble.add(new HoghmLabelArea("• "+line));
        body.add(bubble);
    }

    private static Column step(Model.PlanStep step,int number) {
        Column row=new Column(1);
        String title=number+".  "+Objects.toString(step.title(),step.step());
        boolean yours="gate".equals(step.kind());
        Fold fold=new Fold(title,"hoghm.review.step."+number,Ui.hint(yours?"you decide":Objects.toString(step.by(),"")),()->task(step)).bold();
        fold.head.setToolTipText(yours?"What you will be asked":"What this step has to do");
        row.add(fold);
        if(step.onlyIf()!=null) row.add(note("Only if "+step.onlyIf(),"grey"));
        if(step.back()!=null) row.add(note(step.back(),"waits"));
        return row;
    }

    private static Column note(String text,String mood) {
        Column indented=new Column(0,0,20,0);
        indented.add(HoghmLabelArea.colored(text,mood));
        return indented;
    }

    private static javax.swing.JComponent task(Model.PlanStep step) {
        String task=Objects.toString(step.task(),"").strip();
        if(task.isEmpty()) return HoghmLabelArea.colored("The plan says nothing more about it.","grey");
        return "agent".equals(step.kind()) || "gate".equals(step.kind())?new MarkdownPane(task,true):HoghmLabelArea.mono(task);
    }
}
