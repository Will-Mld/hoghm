package dev.hoghm.idea.core;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** The findings of a question that the user has ticked, and the answer that they make. */
public final class Ticks {
    private final Set<String> on=new HashSet<>();
    private boolean touched;

    public boolean has(String id) { return on.contains(id); }

    public void set(String id,boolean value) {
        touched=true;
        if(value) on.add(id);
        else on.remove(id);
    }

    public void all(List<Model.Finding> items) {
        touched=true;
        items.forEach(x->on.add(x.id()));
    }

    public void none() {
        touched=true;
        on.clear();
    }

    /** "all", "none", "1, 3", or null when the user has not touched them. */
    public String answer(List<Model.Finding> items) {
        if(!touched) return null;
        List<String> chosen=items.stream().map(Model.Finding::id).filter(on::contains).toList();
        if(chosen.isEmpty()) return "none";
        return chosen.size()==items.size()?"all":String.join(", ",chosen);
    }

    public String count(List<Model.Finding> items) {
        return items.stream().filter(x->on.contains(x.id())).count()+" of "+items.size()+" ticked";
    }
}
