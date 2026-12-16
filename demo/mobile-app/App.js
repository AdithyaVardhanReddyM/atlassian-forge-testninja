// Ninja Tasks (mobile): the app TestNinja tests on cloud Android and iPhone devices in development
// and demos. A task list with the gestures phone users expect: swipe a task left to delete it,
// pull the list down to refresh, long-press a task for Edit / Duplicate / Delete, tap the circle
// to complete it. Only React Native's own building blocks, so it builds for any device.
import { StatusBar } from 'expo-status-bar';
import { useMemo, useRef, useState } from 'react';
import {
  Animated, FlatList, KeyboardAvoidingView, Modal, PanResponder, Platform, Pressable, RefreshControl,
  StyleSheet, Text, TextInput, View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

const ACCENT = '#c4420a';
const SEED = [
  { id: '1', title: 'Buy milk', done: false },
  { id: '2', title: 'Call the bank', done: false },
  { id: '3', title: 'Book the dentist', done: true },
];
// How far a row must be dragged left before it stays open on Delete.
const SWIPE_OPEN = 80;
const DELETE_WIDTH = 96;

export default function App() {
  const [tasks, setTasks] = useState(SEED);
  const [draft, setDraft] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [menuFor, setMenuFor] = useState(null);
  const [editing, setEditing] = useState(null);
  const left = tasks.filter((t) => !t.done).length;

  const add = () => {
    const title = draft.trim();
    if (!title) return;
    setTasks((ts) => [{ id: String(Date.now()), title, done: false }, ...ts]);
    setDraft('');
  };
  const toggle = (id) => setTasks((ts) => ts.map((t) => (t.id === id ? { ...t, done: !t.done } : t)));
  const remove = (id) => setTasks((ts) => ts.filter((t) => t.id !== id));
  const duplicate = (task) => setTasks((ts) => {
    const i = ts.findIndex((t) => t.id === task.id);
    const copy = { id: String(Date.now()), title: `${task.title} (copy)`, done: false };
    return [...ts.slice(0, i + 1), copy, ...ts.slice(i + 1)];
  });
  const refresh = () => {
    setRefreshing(true);
    setTimeout(() => { setRefreshing(false); setUpdatedAt(new Date()); }, 900);
  };

  return (
    <SafeAreaProvider>
    <SafeAreaView style={styles.screen}>
      <StatusBar style="dark" />
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={styles.header}>
          <Text style={styles.title} accessibilityRole="header">Ninja Tasks</Text>
          <Text style={styles.subtitle}>
            {left === 1 ? '1 task left' : `${left} tasks left`}
            {updatedAt ? ' · Updated just now' : ''}
          </Text>
        </View>
        <View style={styles.addRow}>
          <TextInput value={draft} onChangeText={setDraft} placeholder="New task" style={styles.input}
            accessibilityLabel="New task" returnKeyType="done" onSubmitEditing={add} />
          <Pressable onPress={add} accessibilityRole="button" accessibilityLabel="Add task"
            style={({ pressed }) => [styles.addButton, pressed && { opacity: 0.85 }]}>
            <Text style={styles.addText}>Add</Text>
          </Pressable>
        </View>
        <FlatList
          data={tasks}
          keyExtractor={(t) => t.id}
          contentContainerStyle={{ paddingBottom: 40 }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={ACCENT} colors={[ACCENT]} />}
          ListEmptyComponent={<Text style={styles.empty}>No tasks. Add one above.</Text>}
          renderItem={({ item }) => (
            <SwipeRow task={item} onDelete={() => remove(item.id)} onToggle={() => toggle(item.id)}
              onLongPress={() => setMenuFor(item)} />
          )}
        />
      </KeyboardAvoidingView>

      <Sheet visible={!!menuFor} title={menuFor?.title} onClose={() => setMenuFor(null)} actions={[
        { label: 'Edit', onPress: () => { setEditing(menuFor); setMenuFor(null); } },
        { label: 'Duplicate', onPress: () => { duplicate(menuFor); setMenuFor(null); } },
        { label: 'Delete', danger: true, onPress: () => { remove(menuFor.id); setMenuFor(null); } },
      ]} />
      <EditSheet task={editing} onClose={() => setEditing(null)}
        onSave={(title) => { setTasks((ts) => ts.map((t) => (t.id === editing.id ? { ...t, title } : t))); setEditing(null); }} />
    </SafeAreaView>
    </SafeAreaProvider>
  );
}

// A task row that slides left to show Delete. It also offers Delete as an accessibility action,
// so screen readers (and testing tools) reach it without the gesture.
function SwipeRow({ task, onDelete, onToggle, onLongPress }) {
  const x = useRef(new Animated.Value(0)).current;
  const open = useRef(false);
  const settle = (to) => {
    open.current = to !== 0;
    Animated.spring(x, { toValue: to, useNativeDriver: true, bounciness: 0 }).start();
  };
  const pan = useMemo(() => PanResponder.create({
    onMoveShouldSetPanResponder: (_e, g) => Math.abs(g.dx) > 8 && Math.abs(g.dx) > Math.abs(g.dy),
    onPanResponderMove: (_e, g) => {
      const base = open.current ? -DELETE_WIDTH : 0;
      x.setValue(Math.min(0, Math.max(-DELETE_WIDTH * 1.4, base + g.dx)));
    },
    onPanResponderRelease: (_e, g) => {
      const base = open.current ? -DELETE_WIDTH : 0;
      settle(base + g.dx < -SWIPE_OPEN ? -DELETE_WIDTH : 0);
    },
    onPanResponderTerminate: () => settle(open.current ? -DELETE_WIDTH : 0),
  }), [x]);

  return (
    <View style={styles.rowWrap}>
      <Pressable onPress={onDelete} accessibilityRole="button" accessibilityLabel={`Delete ${task.title}`} style={styles.deleteBehind}>
        <Text style={styles.deleteText}>Delete</Text>
      </Pressable>
      <Animated.View style={[styles.row, { transform: [{ translateX: x }] }]} {...pan.panHandlers}>
        <Pressable onPress={onToggle} hitSlop={10} accessibilityRole="checkbox" accessibilityState={{ checked: task.done }}
          accessibilityLabel={task.done ? `Mark ${task.title} as not done` : `Complete ${task.title}`}
          style={[styles.check, task.done && styles.checkDone]}>
          {task.done && <Text style={styles.checkMark}>✓</Text>}
        </Pressable>
        <Pressable onLongPress={onLongPress} delayLongPress={450} style={styles.rowText}
          accessibilityLabel={task.title} accessibilityHint="Long-press for more actions"
          accessibilityActions={[{ name: 'delete', label: 'Delete' }, { name: 'longpress', label: 'More actions' }]}
          onAccessibilityAction={(e) => (e.nativeEvent.actionName === 'delete' ? onDelete() : onLongPress())}>
          <Text style={[styles.taskTitle, task.done && styles.taskDone]}>{task.title}</Text>
        </Pressable>
      </Animated.View>
    </View>
  );
}

function Sheet({ visible, title, actions, onClose }) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      {/* The backdrop is its own element next to the sheet: wrapping the sheet in a labelled
          Pressable would hide the menu items from screen readers on iPhone. */}
      <View style={styles.backdrop}>
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityRole="button" accessibilityLabel="Close menu" />
        <View style={styles.sheet}>
          <Text style={styles.sheetTitle} numberOfLines={1}>{title}</Text>
          {actions.map((a) => (
            <Pressable key={a.label} onPress={a.onPress} accessibilityRole="button" accessibilityLabel={a.label}
              style={({ pressed }) => [styles.sheetItem, pressed && { backgroundColor: '#f4f4f2' }]}>
              <Text style={[styles.sheetText, a.danger && { color: '#c9372c' }]}>{a.label}</Text>
            </Pressable>
          ))}
          <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Cancel" style={styles.sheetItem}>
            <Text style={[styles.sheetText, { color: '#6d6e6f' }]}>Cancel</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

function EditSheet({ task, onClose, onSave }) {
  const [text, setText] = useState('');
  return (
    <Modal visible={!!task} transparent animationType="fade" onShow={() => setText(task?.title || '')} onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <View style={styles.sheet}>
          <Text style={styles.sheetTitle}>Edit task</Text>
          <TextInput value={text} onChangeText={setText} style={[styles.input, { marginHorizontal: 16 }]} autoFocus
            accessibilityLabel="Task title" />
          <View style={{ flexDirection: 'row', justifyContent: 'flex-end', gap: 8, padding: 16 }}>
            <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Cancel" style={styles.ghostButton}>
              <Text style={styles.sheetText}>Cancel</Text>
            </Pressable>
            <Pressable onPress={() => text.trim() && onSave(text.trim())} accessibilityRole="button" accessibilityLabel="Save"
              style={styles.addButton}>
              <Text style={styles.addText}>Save</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f9f8f8' },
  header: { paddingHorizontal: 20, paddingTop: 12, paddingBottom: 8 },
  title: { fontSize: 30, fontWeight: '800', color: '#1e1f21', letterSpacing: -0.5 },
  subtitle: { marginTop: 2, fontSize: 15, color: '#6d6e6f' },
  addRow: { flexDirection: 'row', gap: 8, paddingHorizontal: 16, paddingVertical: 12 },
  input: { flex: 1, height: 44, borderRadius: 12, borderWidth: 1, borderColor: '#d9d6d5', backgroundColor: '#fff', paddingHorizontal: 14, fontSize: 16 },
  addButton: { height: 44, paddingHorizontal: 18, borderRadius: 12, backgroundColor: ACCENT, alignItems: 'center', justifyContent: 'center' },
  addText: { color: '#fff', fontWeight: '700', fontSize: 16 },
  rowWrap: { marginHorizontal: 16, marginVertical: 5, borderRadius: 14, overflow: 'hidden', backgroundColor: '#c9372c' },
  deleteBehind: { position: 'absolute', right: 0, top: 0, bottom: 0, width: DELETE_WIDTH, alignItems: 'center', justifyContent: 'center' },
  deleteText: { color: '#fff', fontWeight: '700', fontSize: 15 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 14, paddingVertical: 14, backgroundColor: '#fff', borderRadius: 14, borderWidth: 1, borderColor: '#edeae9' },
  check: { width: 26, height: 26, borderRadius: 13, borderWidth: 2, borderColor: '#b7b4b3', alignItems: 'center', justifyContent: 'center' },
  checkDone: { backgroundColor: '#5a7f2b', borderColor: '#5a7f2b' },
  checkMark: { color: '#fff', fontSize: 15, fontWeight: '800', marginTop: -1 },
  rowText: { flex: 1, paddingVertical: 2 },
  taskTitle: { fontSize: 17, color: '#1e1f21' },
  taskDone: { color: '#9a9897', textDecorationLine: 'line-through' },
  empty: { textAlign: 'center', marginTop: 40, color: '#6d6e6f', fontSize: 15 },
  backdrop: { flex: 1, backgroundColor: 'rgba(30,31,33,0.35)', justifyContent: 'flex-end' },
  sheet: { backgroundColor: '#fff', borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingTop: 16, paddingBottom: 28 },
  sheetTitle: { fontSize: 13, fontWeight: '700', color: '#6d6e6f', textAlign: 'center', paddingHorizontal: 24, marginBottom: 8 },
  sheetItem: { paddingVertical: 15, alignItems: 'center' },
  sheetText: { fontSize: 17, color: '#1e1f21', fontWeight: '600' },
  ghostButton: { height: 44, paddingHorizontal: 18, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
});
