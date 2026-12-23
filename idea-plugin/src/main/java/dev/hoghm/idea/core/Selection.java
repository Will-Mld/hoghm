package dev.hoghm.idea.core;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

public final class Selection {
    private Selection() {}
    public static int priority(Model.Item item) {
        return switch(item.kind()) {
            case "plan", "gate", "failed" -> 0;
            case "question" -> item.blocking() ? 0 : 1;
            case "proposal" -> 2;
            default -> 3;
        };
    }
    public static Optional<Model.Item> first(List<Model.Item> items) {
        Model.Item best=null;
        for (Model.Item i:items) if (best==null || priority(i)<priority(best)) best=i;
        return Optional.ofNullable(best);
    }
    /** Run and round are part of the key, so drafts never migrate between items. */
    public static final class Drafts {
        private final Map<String,String> text=new HashMap<>();
        private static String key(String run,Model.Item item) { return run + "\0" + item.key(); }
        public synchronized void put(String run,Model.Item item,String value) { text.put(key(run,item),value); }
        public synchronized String get(String run,Model.Item item) { return text.getOrDefault(key(run,item),""); }
        public synchronized void remove(String run,Model.Item item) { text.remove(key(run,item)); }
    }
}
